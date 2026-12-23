"""Universal, deterministic query execution engine.

Pipeline (every frontend uses exactly this):

  1. resolve   - turn ``from.refs`` into entity IDs (ambiguity reported, never guessed)
  2. select    - subject entities = ``from`` set filtered by ``where``     [SELECTION SCOPE]
  3. expand    - follow ``expand`` steps from each subject to build fact rows.
                 Step filters restrict what is traversed.  ``where`` does NOT restrict
                 expansion, so related records outside the selection filter are still
                 reachable and countable                                   [CALCULATION SCOPE]
  4. group     - bucket fact rows by ``group_by`` dimensions
  5. aggregate - every measure works on the DISTINCT entities of its alias inside each
                 group (no double counting when a machine is reached by several paths),
                 reporting included / excluded records and supporting evidence
  6. having / order / rank / limit / page / compare

All ordering is explicit (natural ID order, then ``order_by``; NULLs last) so identical
input data + identical spec => identical output.
"""
from __future__ import annotations

import json
import math
import re
import time

from . import config
from .access import MASK
from .conditions import describe
from .resolve import resolve
from .spec import SUBJECT, Plan, SpecError, compile_plan, describe_scope
from .util import clean_number, is_missing, natural_key, to_number

_TOKEN = re.compile(r"(\d+)")


# ------------------------------------------------------------------ sorting
def _nat_str(s: str):
    return tuple((0, int(t), "") if t.isdigit() else (1, 0, t.casefold())
                 for t in _TOKEN.split(s) if t != "")


def _sort_key(v):
    if isinstance(v, bool):
        return (1, int(v), ())
    if isinstance(v, (int, float)):
        return (0, float(v), ())
    if isinstance(v, list):
        return (3, 0, tuple(_nat_str(str(x)) for x in v))
    return (2, 0, _nat_str(str(v)))


def _stable_sort(rows, key_fn, desc):
    """Stable sort that always places NULLs last, ascending or descending."""
    present = [r for r in rows if key_fn(r) is not None]
    absent = [r for r in rows if key_fn(r) is None]
    present.sort(key=lambda r: _sort_key(key_fn(r)), reverse=desc)
    return present + absent


# ------------------------------------------------------------- measure eval
def _eval_measure(ds, m, ids, want_support):
    scope = [i for i in ids if m.filter_pred is None or m.filter_pred(i)]
    filtered_out = len(ids) - len(scope)
    support, excluded, value = [], 0, None
    included = 0

    def sup(i, val, status):
        if want_support:
            support.append(dict(id=i, display=ds.display(i), value=val, status=status))

    if m.fn == "count" and m.field is None:
        value = len(scope); included = len(scope)
        for i in scope:
            sup(i, None, "counted")
    elif m.fn == "count":
        for i in scope:
            raw = ds.value(i, m.field)
            if is_missing(raw):
                excluded += 1; sup(i, None, "excluded_missing")
            else:
                included += 1; sup(i, raw, "counted")
        value = included
    elif m.fn == "count_distinct":
        seen = set()
        if m.field is None:
            seen = set(scope); included = len(scope)
            for i in scope:
                sup(i, None, "counted")
        else:
            for i in scope:
                raw = ds.value(i, m.field)
                if is_missing(raw):
                    excluded += 1; sup(i, None, "excluded_missing"); continue
                included += 1
                n = to_number(raw) if m.ftype == "number" else None
                seen.add(("n", n) if n is not None else ("s", json.dumps(raw, sort_keys=True)
                                                           if isinstance(raw, (list, dict)) else str(raw).strip()))
                sup(i, raw, "counted")
        value = len(seen)
    elif m.fn == "collect":
        vals = {}
        for i in scope:
            if m.field is None:
                vals[ds.display(i)] = None; included += 1; sup(i, ds.display(i), "listed")
                continue
            raw = ds.value(i, m.field)
            if is_missing(raw):
                excluded += 1; sup(i, None, "excluded_missing"); continue
            included += 1
            for x in (raw if isinstance(raw, list) else [raw]):
                vals[clean_number(x) if isinstance(x, float) else x] = None
            sup(i, raw, "listed")
        value = sorted(vals, key=lambda v: _sort_key(v))
    else:  # sum / avg / min / max
        nums = []
        for i in scope:
            raw = ds.value(i, m.field)
            if is_missing(raw):
                excluded += 1; sup(i, None, "excluded_missing"); continue
            n = to_number(raw)
            if n is None:
                excluded += 1; sup(i, raw, "excluded_non_numeric"); continue
            nums.append(n); included += 1; sup(i, clean_number(n), "included")
        if nums:
            value = {"sum": lambda: math.fsum(nums), "avg": lambda: math.fsum(nums) / len(nums),
                     "min": lambda: min(nums), "max": lambda: max(nums)}[m.fn]()
            value = clean_number(value)

    numeric = m.fn in ("sum", "avg", "min", "max")
    if numeric and included == 0:
        status = "unsupported"            # no recorded values: never reported as a verified result
    elif excluded:
        status = "partial"
    else:
        status = "complete"
    cap = config.LIMITS["max_supporting"]
    return dict(fn=m.fn, field=m.field, alias=m.alias, unit=m.unit, value=value, status=status,
                verified=(status == "complete"), n_scope=len(scope), n_included=included,
                n_excluded=excluded, n_filtered_out=filtered_out,
                supporting=support[:cap], supporting_truncated=len(support) > cap)


# --------------------------------------------------------------- the engine
def _resolve_subjects(ds, plan: Plan, access):
    ids = list(plan.ids)
    ambiguities, unresolved = [], []
    for ref in plan.refs:
        r = resolve(ds, ref, access, [plan.entity])
        if r["status"] == "none":
            unresolved.append(ref)
        elif r["status"] == "unique" or plan.on_ambiguous == "all":
            ids.extend(m["id"] for m in r["matches"])
        else:
            ambiguities.append(r)
    if unresolved:
        raise SpecError([dict(code="ENTITY_NOT_RESOLVED", path="/from/refs",
                              message=f"No {plan.entity} matches '{u}'.") for u in unresolved])
    return sorted(set(ids), key=natural_key), ambiguities


def _expand(ds, plan: Plan, subjects):
    rows = [{SUBJECT: s} for s in subjects]
    cap = config.LIMITS["max_fact_rows"]
    for st in plan.steps:
        cache = {}
        new = []
        for row in rows:
            src = row[st.from_alias]
            nbrs = []
            if src is not None:
                if src not in cache:
                    cache[src] = [n for n in ds.neighbors(src, st.triple, st.direction)
                                  if st.filter_pred is None or st.filter_pred(n)]
                nbrs = cache[src]
            if nbrs:
                for n in nbrs:
                    r = dict(row); r[st.alias] = n; new.append(r)
            elif not st.required:
                r = dict(row); r[st.alias] = None; new.append(r)
            if len(new) > cap:
                raise SpecError([dict(code="QUERY_TOO_LARGE", path="/expand",
                                      message=f"Expansion exceeds {cap} fact rows; add filters or fewer steps.")])
        rows = new
    return rows


def _field_out(ds, access, col, eid):
    if eid is None:
        return None
    raw = ds.value(eid, col.field)
    if col.sensitive and not access.contacts and not is_missing(raw):
        return MASK
    if col.type == "number":
        n = to_number(raw)
        return clean_number(n) if n is not None else (None if is_missing(raw) else raw)
    return None if is_missing(raw) else raw


def _group_dim_value(ds, col, eid):
    if eid is None:
        return None
    if col.kind == "entity":
        return eid
    raw = ds.value(eid, col.field)
    if is_missing(raw):
        return None
    if col.type == "number":
        n = to_number(raw)
        return clean_number(n) if n is not None else raw
    return str(raw).strip() if isinstance(raw, str) else raw


def execute(ds, spec, access, page=None, include_supporting=True) -> dict:
    t0 = time.perf_counter()
    plan = compile_plan(ds, spec, access)
    subjects_all, ambiguities = _resolve_subjects(ds, plan, access)
    if ambiguities:
        return dict(status="ambiguous", spec=plan.spec, ambiguities=ambiguities,
                    message="Some references match several entities. Choose explicit IDs "
                            "(from.ids) or set from.on_ambiguous to 'all'.")
    base = subjects_all if (plan.ids or plan.refs) else list(ds.ids_by_type[plan.entity])
    subjects = [s for s in base if plan.where_pred is None or plan.where_pred(s)]
    fact_rows = _expand(ds, plan, subjects)

    if plan.mode == "rows":
        result = _rows_mode(ds, plan, access, fact_rows)
    else:
        result = _groups_mode(ds, plan, access, fact_rows, include_supporting)
    rows, calculations, warnings = result["rows"], result["calculations"], result["warnings"]
    columns = [dict(key=c.key, label=c.label, kind=c.kind, type=c.type, unit=c.unit,
                    alias=c.alias, field=c.field, entity_type=c.entity_type) for c in plan.columns]

    # ---- default order, user order, rank, limit ---------------------------
    for key, direction in reversed(plan.order_by):
        rows = _stable_sort(rows, lambda r, k=key: r.get(k), direction == "desc")
    if plan.rank and plan.order_by:
        key = plan.order_by[0][0]
        prev, rank_val = None, None
        for idx, r in enumerate(rows):          # rows are already sorted by the first key
            v = r.get(key)
            if v is None:
                r["rank"] = None
                continue
            sk = _sort_key(v)
            if sk != prev:
                rank_val, prev = idx + 1, sk    # standard competition ranking (1,2,2,4)
            r["rank"] = rank_val
        columns.insert(0, dict(key="rank", label="Rank", kind="rank", type="number", unit=None,
                               alias=None, field=None, entity_type=None))
    if plan.limit:
        rows = rows[:plan.limit]
    total_rows = len(rows)

    comparison = _comparison(plan, rows, columns) if plan.compare else None
    page = page or {}
    size = min(max(int(page.get("size", config.LIMITS["default_page_size"])), 1), config.LIMITS["max_page_size"])
    offset = max(int(page.get("offset", 0)), 0)
    out_rows = rows[offset:offset + size]

    scope = dict(subject_entity=plan.entity,
                 subjects_selected=len(subjects), subjects_considered=len(base),
                 selection=describe(plan.where_node) if plan.where_node else None,
                 fact_rows=len(fact_rows),
                 expansion=[s.describe() + f"  AS {s.alias}" for s in plan.steps])
    return dict(status="ok", spec=plan.spec, mode=plan.mode, columns=columns, rows=out_rows,
                empty=total_rows == 0,
                page=dict(offset=offset, size=size, total_rows=total_rows, returned=len(out_rows)),
                scope=scope, calculations=calculations, comparison=comparison,
                warnings=plan.warnings + warnings,
                meta=dict(data_version=ds.version, elapsed_ms=round((time.perf_counter() - t0) * 1000, 2)))


# --------------------------------------------------------------- rows mode
def _rows_mode(ds, plan, access, fact_rows):
    aliases = [SUBJECT] + [s.alias for s in plan.steps]
    fact_rows = sorted(fact_rows, key=lambda r: tuple((r[a] is None, natural_key(r[a] or "")) for a in aliases))
    out, seen = [], set()
    for fr in fact_rows:
        row, refs = {}, {}
        for c in plan.columns:
            eid = fr[c.alias]
            if c.kind == "entity":
                row[c.key] = ds.display(eid) if eid else None
            else:
                row[c.key] = _field_out(ds, access, c, eid)
            if eid:
                refs[c.key] = eid
        if plan.distinct:
            sig = json.dumps([row[c.key] for c in plan.columns], sort_keys=True, default=str)
            if sig in seen:
                continue
            seen.add(sig)
        row["_refs"] = refs
        out.append(row)
    return dict(rows=out, calculations=[], warnings=[])


# ------------------------------------------------------------- groups mode
def _groups_mode(ds, plan, access, fact_rows, include_supporting):
    aliases = list(plan.alias_types)
    groups: dict[tuple, dict] = {}
    for fr in fact_rows:
        key = tuple(_group_dim_value(ds, d, fr[d.alias]) if d.kind == "field"
                    else fr[d.alias] for d in plan.dims)
        # field dims need the entity of that alias too (for refs); keep per-row entity ids
        acc = groups.get(key)
        if acc is None:
            acc = groups[key] = dict(ids={a: {} for a in aliases}, dim_ids={})
        for a, i in fr.items():
            if i is not None:
                acc["ids"][a][i] = None
        for d, k in zip(plan.dims, key):
            if d.kind == "entity":
                acc["dim_ids"][d.key] = k
    if not plan.dims and not groups:
        groups[()] = dict(ids={a: {} for a in aliases}, dim_ids={})   # global aggregate over empty set

    ordered = sorted(groups.items(), key=lambda kv: tuple(
        (v is None, _nat_str(ds.display(v)) if (d.kind == "entity" and v is not None) else
         (_sort_key(v) if v is not None else ())) for d, v in zip(plan.dims, kv[0])))

    rows, kept_ids = [], []
    for key, acc in ordered:
        row, refs, calc = {}, {}, {}
        for d, v in zip(plan.dims, key):
            if d.kind == "entity":
                row[d.key] = ds.display(v) if v else None
                if v:
                    refs[d.key] = v
            else:
                row[d.key] = v
        for c in plan.columns:
            if c.kind == "field" and c.key not in row:             # select of a grouped entity's field
                eid = acc["dim_ids"].get(c.alias)
                row[c.key] = _field_out(ds, access, c, eid)
                if eid:
                    refs[c.key] = eid
        for m in plan.measures:
            ids = sorted(acc["ids"][m.alias], key=natural_key)
            r = _eval_measure(ds, m, ids, include_supporting)
            row[m.name] = r["value"]
            calc[m.name] = r
        if plan.having_pred is not None and not plan.having_pred(row):
            continue
        row["_refs"], row["_calc"] = refs, calc
        rows.append(row)
        kept_ids.append(acc)

    # ---- totals over the DISTINCT entities of all retained groups -------------
    calculations, warnings = [], []
    union = {a: {} for a in aliases}
    membership = {a: {} for a in aliases}
    for acc in kept_ids:
        for a in aliases:
            for i in acc["ids"][a]:
                union[a][i] = None
                membership[a][i] = membership[a].get(i, 0) + 1
    for m in plan.measures:
        ids = sorted(union[m.alias], key=natural_key)
        r = _eval_measure(ds, m, ids, True)
        calculations.append(dict(name=m.name, label=m.label, scope=describe_scope(plan, m),
                                 groups=len(rows), **r))
        if r["status"] == "partial":
            warnings.append(dict(code="PARTIAL_CALCULATION", measure=m.name,
                                 message=f"{m.label}: {r['n_excluded']} of {r['n_scope']} record(s) "
                                         f"were excluded because the value is missing or non-numeric."))
        if r["status"] == "unsupported":
            warnings.append(dict(code="UNSUPPORTED_CALCULATION", measure=m.name,
                                 message=f"{m.label}: no recorded values exist, so no result is reported."))
    if plan.dims:
        multi = {a: sum(1 for c in membership[a].values() if c > 1) for a in aliases}
        notes = [f"{n} {plan.alias_types[a]} ({a}) entities appear in more than one group"
                 for a, n in multi.items() if n and any(m.alias == a and m.fn in ("count", "sum", "avg") for m in plan.measures)]
        if notes:
            warnings.append(dict(code="ENTITIES_IN_MULTIPLE_GROUPS",
                                 message="; ".join(notes) + ". Per-group figures overlap; the overall "
                                         "totals count each entity once."))
    return dict(rows=rows, calculations=calculations, warnings=warnings)


# -------------------------------------------------------------- comparison
def _comparison(plan, rows, columns):
    if len(rows) < 2:
        return dict(error="Comparison needs at least two result rows.")
    if len(rows) > 20:
        return dict(error="Comparison supports at most 20 rows; narrow the selection.")
    ent_cols = [c for c in columns if c["kind"] == "entity"]
    label_cols = ent_cols[:1] or columns[:1]
    labels = [" / ".join(str(r.get(c["key"])) for c in label_cols) for r in rows]
    metrics = []
    for c in columns:
        if c in label_cols or c["kind"] == "rank":
            continue
        vals = [r.get(c["key"]) for r in rows]
        same = len({json.dumps(v, sort_keys=True, default=str) for v in vals}) == 1
        m = dict(key=c["key"], label=c["label"], unit=c["unit"], type=c["type"], values=vals,
                 all_equal=same)
        nums = [v for v in vals if isinstance(v, (int, float)) and not isinstance(v, bool)]
        if c["type"] == "number" and nums:
            lo, hi = min(nums), max(nums)
            m["numeric"] = dict(min=lo, max=hi, difference=clean_number(hi - lo),
                                min_labels=[l for l, v in zip(labels, vals) if v == lo],
                                max_labels=[l for l, v in zip(labels, vals) if v == hi])
        metrics.append(m)
    return dict(labels=labels, metrics=metrics,
                differing=[m["key"] for m in metrics if not m["all_equal"]])


def validate(ds, spec, access) -> dict:
    """Validate without executing: returns normalised spec + output columns."""
    try:
        plan = compile_plan(ds, spec, access)
    except SpecError as e:
        return dict(valid=False, issues=e.issues)
    return dict(valid=True, issues=[], spec=plan.spec, mode=plan.mode,
                columns=[dict(key=c.key, label=c.label, kind=c.kind, type=c.type, unit=c.unit)
                         for c in plan.columns],
                aliases={a: t for a, t in plan.alias_types.items()})
