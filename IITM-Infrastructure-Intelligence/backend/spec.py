"""Query specification v1: validation, normalisation and compilation.

A spec is plain JSON.  ``compile_plan`` validates every key against an explicit
whitelist and returns a Plan (compiled predicates + resolved relationships) or
raises SpecError with *all* problems found (code, JSON path, message, hint).
Nothing in a spec is ever evaluated as code.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable

from . import config
from .conditions import (CStep, Env, Issues, STEP_KEYS_EXPAND, compile_node, describe,
                         entity_env, resolve_step)
from .schema import AGG_LABELS, field_info

TOP_KEYS = {"version", "title", "description", "from", "where", "expand", "group_by", "measures",
            "select", "having", "order_by", "limit", "distinct", "rank", "compare"}
FROM_KEYS = {"entity", "ids", "refs", "on_ambiguous"}
ALIAS_RE = re.compile(r"^[a-z][a-z0-9_]{0,30}$")
NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
SUBJECT = "subject"
NUMERIC_FNS = {"sum", "avg", "min", "max"}


class SpecError(Exception):
    def __init__(self, issues):
        super().__init__("; ".join(i["message"] for i in issues))
        self.issues = list(issues)


@dataclass
class Column:
    key: str
    label: str
    kind: str                  # entity | field | measure
    alias: str | None = None
    field: str | None = None
    type: str = "string"
    unit: str | None = None
    entity_type: str | None = None
    sensitive: bool = False


@dataclass
class Measure:
    name: str
    label: str
    fn: str
    alias: str
    field: str | None
    unit: str | None
    ftype: str | None
    filter_pred: Callable | None = None
    filter_node: dict | None = None


@dataclass
class Plan:
    spec: dict
    entity: str
    ids: list
    refs: list
    on_ambiguous: str
    where_pred: Callable | None
    where_node: dict | None
    steps: list
    alias_types: dict
    mode: str                                  # rows | groups
    dims: list                                 # list[Column] (group dimensions)
    measures: list
    columns: list                              # output columns, in order
    having_pred: Callable | None
    having_node: dict | None
    order_by: list                             # [(column key, 'asc'|'desc')]
    limit: int | None
    distinct: bool
    rank: bool
    compare: bool
    warnings: list = field(default_factory=list)


def _check_field(ds, access, issues, etype, fname, path, *, allow_list=False, numeric=False,
                 purpose="use"):
    if not isinstance(fname, str) or fname not in ds.all_fields(etype):
        known = [u for u in config.KNOWN_UNRECORDED if u["entity"] == etype and u["field"] == fname]
        hint = (f"'{fname}' is not recorded: the source workbook column "
                f"'{known[0]['workbook_column']}' contains no values.") if known else \
            f"Available fields on {etype}: {sorted(ds.all_fields(etype))}"
        issues.add("FIELD_NOT_FOUND", path, f"Field '{fname}' does not exist on {etype}.", hint)
        return None
    if fname in config.SENSITIVE_FIELDS and purpose != "select" and not access.contacts:
        issues.add("FIELD_RESTRICTED", path,
                   f"Field '{fname}' contains contact information and requires authorised access.")
        return None
    info = field_info(ds, etype, fname)
    if info["type"] == "list" and not allow_list:
        issues.add("FIELD_TYPE_NOT_ALLOWED", path, f"List field '{fname}' cannot be used for {purpose}.")
        return None
    if numeric and info["type"] != "number":
        issues.add("FIELD_NOT_NUMERIC", path,
                   f"Field '{fname}' is {info['type']}; this aggregation needs a numeric field.")
        return None
    return info


def _parse_ref(item, path, issues):
    """Accept 'alias', 'alias.field' or {alias, field?}."""
    if isinstance(item, str):
        a, _, f = item.partition(".")
        return a, (f or None), {}
    if isinstance(item, dict):
        return item.get("alias", SUBJECT), item.get("field"), item
    issues.add("INVALID_REFERENCE", path, "Expected 'alias', 'alias.field' or an object.")
    return None, None, {}


def compile_plan(ds, spec: Any, access) -> Plan:
    issues = Issues()
    if not isinstance(spec, dict):
        raise SpecError([dict(code="INVALID_SPEC", path="", message="Spec must be a JSON object.")])
    bad = set(spec) - TOP_KEYS
    if bad:
        issues.add("UNKNOWN_KEY", "", f"Unknown top-level key(s): {sorted(bad)}.",
                   f"Allowed: {sorted(TOP_KEYS)}")
    if spec.get("version", 1) != 1:
        issues.add("UNSUPPORTED_VERSION", "/version", "Only spec version 1 is supported.")

    # ------------------------------------------------------------------ from
    frm = spec.get("from")
    entity, ids, refs, on_amb = None, [], [], "error"
    if not isinstance(frm, dict):
        issues.add("MISSING_FROM", "/from", "'from' is required: {entity: <TYPE>, ids?, refs?}.")
    else:
        extra = set(frm) - FROM_KEYS
        if extra:
            issues.add("UNKNOWN_KEY", "/from", f"Unknown key(s) in 'from': {sorted(extra)}.")
        entity = frm.get("entity")
        if entity not in config.ENTITY_FILES:
            issues.add("UNKNOWN_ENTITY", "/from/entity", f"Unknown entity '{entity}'.",
                       f"Known: {sorted(config.ENTITY_FILES)}")
            entity = None
        raw_ids = frm.get("ids", [])
        if not isinstance(raw_ids, list) or any(not isinstance(i, str) for i in raw_ids):
            issues.add("INVALID_IDS", "/from/ids", "ids must be a list of entity ID strings.")
        elif entity:
            for n, i in enumerate(raw_ids):
                if not ds.has(i):
                    issues.add("ENTITY_NOT_FOUND", f"/from/ids/{n}", f"No entity with id '{i}'.")
                elif ds.type(i) != entity:
                    issues.add("ENTITY_TYPE_MISMATCH", f"/from/ids/{n}",
                               f"'{i}' is a {ds.type(i)}, not a {entity}.")
                else:
                    ids.append(i)
        raw_refs = frm.get("refs", [])
        if not isinstance(raw_refs, list) or any(not isinstance(r, str) or not r.strip() for r in raw_refs):
            issues.add("INVALID_REFS", "/from/refs", "refs must be a list of non-empty strings.")
        else:
            refs = [r.strip() for r in raw_refs]
        on_amb = frm.get("on_ambiguous", "error")
        if on_amb not in ("error", "all"):
            issues.add("INVALID_ON_AMBIGUOUS", "/from/on_ambiguous", "Must be 'error' or 'all'.")
            on_amb = "error"
    if entity is None:
        raise SpecError(issues)

    budget = {"n": 0}
    alias_types = {SUBJECT: entity}

    # ----------------------------------------------------------------- where
    where_pred = where_node = None
    if spec.get("where") is not None:
        where_node = spec["where"]
        where_pred = compile_node(where_node, entity_env(ds, issues, access, entity, budget),
                                  "/where", 1)

    # ---------------------------------------------------------------- expand
    steps: list[CStep] = []
    raw_steps = spec.get("expand", [])
    if not isinstance(raw_steps, list) or len(raw_steps) > config.LIMITS["max_steps"]:
        issues.add("INVALID_EXPAND", "/expand", f"expand must be a list of at most {config.LIMITS['max_steps']} steps.")
        raw_steps = []
    prev = SUBJECT
    counts: dict[str, int] = {}
    for i, raw in enumerate(raw_steps):
        p = f"/expand/{i}"
        if not isinstance(raw, dict):
            issues.add("INVALID_STEP", p, "A step must be an object."); continue
        frm_alias = raw.get("from", prev)
        if frm_alias not in alias_types:
            issues.add("UNKNOWN_ALIAS", p + "/from", f"Alias '{frm_alias}' is not defined yet.",
                       f"Defined aliases: {sorted(alias_types)}")
            continue
        env = entity_env(ds, issues, access, alias_types[frm_alias], budget)
        st = resolve_step(env, alias_types[frm_alias], raw, p, STEP_KEYS_EXPAND)
        if st is None:
            continue
        alias = raw.get("alias")
        if alias is None:
            base = st.to.lower()
            counts[base] = counts.get(base, 0) + 1
            alias = base if counts[base] == 1 and base not in alias_types else f"{base}_{counts[base]}"
            while alias in alias_types:
                counts[base] += 1
                alias = f"{base}_{counts[base]}"
        if not isinstance(alias, str) or not ALIAS_RE.match(alias) or alias == SUBJECT:
            issues.add("INVALID_ALIAS", p + "/alias",
                       f"Alias '{alias}' must match {ALIAS_RE.pattern} and not be '{SUBJECT}'.")
            continue
        if alias in alias_types:
            issues.add("DUPLICATE_ALIAS", p + "/alias", f"Alias '{alias}' is already used.")
            continue
        st.alias, st.from_alias = alias, frm_alias
        if not isinstance(raw.get("required", False), bool):
            issues.add("INVALID_STEP", p + "/required", "required must be true or false.")
        alias_types[alias] = st.to
        steps.append(st)
        prev = alias

    # -------------------------------------------------------------- group_by
    raw_dims = spec.get("group_by")
    dims: list[Column] = []
    if raw_dims is not None:
        if not isinstance(raw_dims, list) or len(raw_dims) > config.LIMITS["max_group_dims"]:
            issues.add("INVALID_GROUP_BY", "/group_by",
                       f"group_by must be a list of at most {config.LIMITS['max_group_dims']} dimensions.")
            raw_dims = []
        for i, d in enumerate(raw_dims):
            p = f"/group_by/{i}"
            alias, fname, obj = _parse_ref(d, p, issues)
            if isinstance(obj, dict) and obj and set(obj) - {"alias", "field", "label"}:
                issues.add("UNKNOWN_KEY", p, f"Unknown dimension key(s): {sorted(set(obj) - {'alias', 'field', 'label'})}.")
                continue
            if alias not in alias_types:
                if alias is not None:
                    issues.add("UNKNOWN_ALIAS", p + "/alias", f"Alias '{alias}' is not defined.",
                               f"Defined aliases: {sorted(alias_types)}")
                continue
            et = alias_types[alias]
            if fname is None:
                col = Column(key=alias, label=(obj.get("label") if isinstance(obj, dict) else None)
                             or config.ENTITY_FILES[et]["label"] + (f" ({alias})" if alias != SUBJECT else ""),
                             kind="entity", alias=alias, entity_type=et)
            else:
                info = _check_field(ds, access, issues, et, fname, p + "/field", purpose="grouping")
                if info is None:
                    continue
                col = Column(key=f"{alias}.{fname}", label=(obj.get("label") if isinstance(obj, dict) else None)
                             or info["label"] + (f" ({alias})" if alias != SUBJECT else ""),
                             kind="field", alias=alias, field=fname, type=info["type"],
                             unit=info["unit"], entity_type=et)
            if all(c.key != col.key for c in dims):
                dims.append(col)

    # -------------------------------------------------------------- measures
    measures: list[Measure] = []
    raw_meas = spec.get("measures", [])
    if not isinstance(raw_meas, list) or len(raw_meas) > config.LIMITS["max_measures"]:
        issues.add("INVALID_MEASURES", "/measures", f"measures must be a list of at most {config.LIMITS['max_measures']}.")
        raw_meas = []
    names = set()
    for i, m in enumerate(raw_meas):
        p = f"/measures/{i}"
        if not isinstance(m, dict) or set(m) - {"name", "fn", "alias", "field", "filter", "label", "unit"}:
            issues.add("INVALID_MEASURE", p, "Measure keys: name, fn, alias, field, filter, label, unit.")
            continue
        fn = m.get("fn")
        if fn not in config.AGG_FUNCTIONS:
            issues.add("UNKNOWN_FUNCTION", p + "/fn", f"Unknown aggregation '{fn}'.",
                       f"Allowed: {config.AGG_FUNCTIONS}")
            continue
        alias = m.get("alias", SUBJECT)
        if alias not in alias_types:
            issues.add("UNKNOWN_ALIAS", p + "/alias", f"Alias '{alias}' is not defined.",
                       f"Defined aliases: {sorted(alias_types)}")
            continue
        et = alias_types[alias]
        fname = m.get("field")
        info = None
        if fname is not None:
            info = _check_field(ds, access, issues, et, fname, p + "/field",
                                allow_list=(fn in ("count", "collect")), numeric=(fn in NUMERIC_FNS),
                                purpose=f"{fn}")
            if info is None:
                continue
        elif fn in NUMERIC_FNS:
            issues.add("MISSING_FIELD", p + "/field", f"'{fn}' requires a numeric field.")
            continue
        name = m.get("name") or f"{fn}_{alias}" + (f"_{fname}" if fname else "")
        if not isinstance(name, str) or not NAME_RE.match(name):
            issues.add("INVALID_NAME", p + "/name", f"Measure name '{name}' must match {NAME_RE.pattern}.")
            continue
        if name in names or any(c.key == name for c in dims):
            issues.add("DUPLICATE_NAME", p + "/name", f"Name '{name}' is already used.")
            continue
        names.add(name)
        fpred = fnode = None
        if m.get("filter") is not None:
            fnode = m["filter"]
            fpred = compile_node(fnode, entity_env(ds, issues, access, et, budget), p + "/filter", 1)
        if m.get("unit") is not None:
            unit = m["unit"]
        elif fn in NUMERIC_FNS:
            unit = info["unit"]
        elif fn == "count_distinct" and fname:
            unit = "distinct values"
        elif fn == "collect":
            unit = None
        else:
            unit = config.ENTITY_FILES[et]["plural"].lower()
        what = info["label"] if info else config.ENTITY_FILES[et]["plural"]
        label = m.get("label") or f"{AGG_LABELS[fn]} of {what}" + (f" ({alias})" if alias != SUBJECT else "")
        measures.append(Measure(name=name, label=label, fn=fn, alias=alias, field=fname, unit=unit,
                                ftype=(info or {}).get("type"), filter_pred=fpred, filter_node=fnode))

    mode = "groups" if (measures or raw_dims is not None) else "rows"
    if mode == "rows" and spec.get("having") is not None:
        issues.add("HAVING_NEEDS_GROUPS", "/having", "'having' needs measures or group_by.")

    # ---------------------------------------------------------------- select
    select_cols: list[Column] = []
    raw_sel = spec.get("select")
    if raw_sel is not None:
        if not isinstance(raw_sel, list) or len(raw_sel) > config.LIMITS["max_select"]:
            issues.add("INVALID_SELECT", "/select", f"select must be a list of at most {config.LIMITS['max_select']} columns.")
            raw_sel = []
        for i, s in enumerate(raw_sel):
            p = f"/select/{i}"
            alias, fname, obj = _parse_ref(s, p, issues)
            if isinstance(obj, dict) and obj and set(obj) - {"alias", "field", "label"}:
                issues.add("UNKNOWN_KEY", p, "Select keys: alias, field, label."); continue
            if alias not in alias_types:
                if alias is not None:
                    issues.add("UNKNOWN_ALIAS", p + "/alias", f"Alias '{alias}' is not defined.",
                               f"Defined aliases: {sorted(alias_types)}")
                continue
            et = alias_types[alias]
            lab = obj.get("label") if isinstance(obj, dict) else None
            if fname is None:
                col = Column(key=alias, label=lab or config.ENTITY_FILES[et]["label"] + (f" ({alias})" if alias != SUBJECT else ""),
                             kind="entity", alias=alias, entity_type=et)
            else:
                info = _check_field(ds, access, issues, et, fname, p + "/field", allow_list=True, purpose="select")
                if info is None:
                    continue
                col = Column(key=f"{alias}.{fname}", label=lab or info["label"] + (f" ({alias})" if alias != SUBJECT else ""),
                             kind="field", alias=alias, field=fname, type=info["type"], unit=info["unit"],
                             entity_type=et, sensitive=info["sensitive"])
                if info["sensitive"] and not access.contacts:
                    pass  # masked at projection time, reported as a warning
            if mode == "groups" and not any(d.key == col.key for d in dims):
                if not any(d.kind == "entity" and d.alias == alias for d in dims):
                    issues.add("SELECT_NOT_GROUPED", p,
                               f"In grouped queries a selected column must be a group dimension or "
                               f"belong to an entity that is itself a group dimension ('{alias}' is not).",
                               "Add the entity to group_by, or aggregate the field with a measure.")
                    continue
            if all(c.key != col.key for c in select_cols):
                select_cols.append(col)

    # ---------------------------------------------------------------- columns
    columns: list[Column] = []
    if mode == "rows":
        if raw_sel is None:
            order = [SUBJECT] + [s.alias for s in steps]
            select_cols = [Column(key=a, label=config.ENTITY_FILES[alias_types[a]]["label"] + (f" ({a})" if a != SUBJECT else ""),
                                  kind="entity", alias=a, entity_type=alias_types[a]) for a in order]
        columns = list(select_cols)
    else:
        columns = list(dims)
        for c in select_cols:
            if all(c.key != x.key for x in columns):
                columns.append(c)
    for m in measures:
        ftype = "list" if m.fn == "collect" else "number"
        columns.append(Column(key=m.name, label=m.label, kind="measure", alias=m.alias, field=m.field,
                              type=ftype, unit=m.unit))
    if not columns:
        issues.add("NO_COLUMNS", "", "The query produces no output columns.")

    # ---------------------------------------------------------------- having
    having_pred = having_node = None
    if mode == "groups" and spec.get("having") is not None:
        coltype = {c.key: c.type for c in columns}
        colkeys = [c.key for c in columns if c.kind in ("measure", "field", "entity")]
        env = Env(ds=ds, issues=issues, access=access, etype=None,
                  get=lambda row, f: row.get(f),
                  ftype=lambda f: coltype.get(f, "string") if f in coltype else None,
                  fnames=lambda: colkeys, budget=budget)
        having_node = spec["having"]
        having_pred = compile_node(having_node, env, "/having", 1)

    # -------------------------------------------------------------- order_by
    order_by: list[tuple] = []
    raw_ord = spec.get("order_by", [])
    if not isinstance(raw_ord, list) or len(raw_ord) > 6:
        issues.add("INVALID_ORDER_BY", "/order_by", "order_by must be a list of at most 6 keys.")
        raw_ord = []
    col_keys = {c.key for c in columns}
    for i, o in enumerate(raw_ord):
        p = f"/order_by/{i}"
        if isinstance(o, str):
            o = {"by": o.lstrip("-"), "dir": "desc" if o.startswith("-") else "asc"}
        if not isinstance(o, dict) or set(o) - {"by", "dir"}:
            issues.add("INVALID_ORDER_BY", p, "Use {by: <column key>, dir: asc|desc}.")
            continue
        d = str(o.get("dir", "asc")).lower()
        if d not in ("asc", "desc"):
            issues.add("INVALID_ORDER_BY", p + "/dir", "dir must be 'asc' or 'desc'.")
            continue
        if o.get("by") not in col_keys:
            issues.add("UNKNOWN_COLUMN", p + "/by", f"'{o.get('by')}' is not an output column.",
                       f"Output columns: {sorted(col_keys)}")
            continue
        order_by.append((o["by"], d))

    limit = spec.get("limit")
    if limit is not None and (not isinstance(limit, int) or isinstance(limit, bool)
                              or not 1 <= limit <= config.LIMITS["max_result_rows"]):
        issues.add("INVALID_LIMIT", "/limit", f"limit must be an integer 1..{config.LIMITS['max_result_rows']}.")
        limit = None
    flags = {}
    for k in ("distinct", "rank", "compare"):
        v = spec.get(k, False)
        if not isinstance(v, bool):
            issues.add("INVALID_FLAG", f"/{k}", f"{k} must be true or false.")
            v = False
        flags[k] = v
    if flags["rank"] and not order_by:
        issues.add("RANK_NEEDS_ORDER", "/rank", "rank requires at least one order_by key.")
    for k in ("title", "description"):
        if spec.get(k) is not None and not isinstance(spec[k], str):
            issues.add("INVALID_TEXT", f"/{k}", f"{k} must be a string.")

    if issues:
        raise SpecError(issues)

    warnings = []
    if any(c.sensitive for c in columns) and not access.contacts:
        warnings.append(dict(code="CONTACT_FIELDS_MASKED",
                             message="Contact fields in this result are masked (restricted access)."))
    norm = _normalise(spec, entity, ids, refs, on_amb, steps, dims, measures, select_cols,
                      order_by, limit, flags, raw_sel)
    return Plan(spec=norm, entity=entity, ids=ids, refs=refs, on_ambiguous=on_amb,
                where_pred=where_pred, where_node=where_node, steps=steps, alias_types=alias_types,
                mode=mode, dims=dims, measures=measures, columns=columns, having_pred=having_pred,
                having_node=having_node, order_by=order_by, limit=limit, distinct=flags["distinct"],
                rank=flags["rank"], compare=flags["compare"], warnings=warnings)


def _normalise(spec, entity, ids, refs, on_amb, steps, dims, measures, select_cols, order_by,
               limit, flags, raw_sel):
    raw_steps = spec.get("expand", []) or []
    n: dict[str, Any] = {"version": 1}
    for k in ("title", "description"):
        if spec.get(k):
            n[k] = spec[k]
    n["from"] = {"entity": entity, "ids": list(ids), "refs": list(refs), "on_ambiguous": on_amb}
    if spec.get("where") is not None:
        n["where"] = spec["where"]
    n["expand"] = []
    for st, raw in zip(steps, [r for r in raw_steps if isinstance(r, dict)]):
        e = dict(alias=st.alias, **{"from": st.from_alias}, relation=st.relation,
                 direction=st.direction, to=st.to, required=st.required)
        if raw.get("filter") is not None:
            e["filter"] = raw["filter"]
        n["expand"].append(e)
    if spec.get("group_by") is not None:
        n["group_by"] = [dict(alias=d.alias, **({"field": d.field} if d.field else {})) for d in dims]
    n["measures"] = [dict(name=m.name, fn=m.fn, alias=m.alias,
                          **({"field": m.field} if m.field else {}),
                          **({"filter": m.filter_node} if m.filter_node else {}),
                          **({"unit": m.unit} if m.unit else {}), label=m.label) for m in measures]
    if raw_sel is not None:
        n["select"] = [dict(alias=c.alias, **({"field": c.field} if c.field else {})) for c in select_cols]
    if spec.get("having") is not None:
        n["having"] = spec["having"]
    n["order_by"] = [dict(by=b, dir=d) for b, d in order_by]
    if limit:
        n["limit"] = limit
    n.update({k: v for k, v in flags.items() if v})
    return n


def describe_scope(plan: Plan, m: Measure) -> str:
    """Plain-language statement of exactly which entities a measure aggregates over."""
    chain, cur = [], m.alias
    while cur != SUBJECT:
        st = next(s for s in plan.steps if s.alias == cur)
        chain.append(st)
        cur = st.from_alias
    chain.reverse()
    et = plan.entity
    path = " then ".join(s.describe() for s in chain) if chain else f"the {et} itself"
    parts = [f"Distinct {plan.alias_types[m.alias]} entities reached from each {et} via {path}"
             if chain else f"Distinct {et} entities"]
    filt = [s.filter_node for s in chain if s.filter_node]
    if filt:
        parts.append("restricted by step filter(s): " + "; ".join(describe(f) for f in filt))
    elif chain:
        parts.append("no restriction on the related entities (every related record counts, "
                     "independent of any selection filter)")
    if m.filter_node:
        parts.append("measure filter: " + describe(m.filter_node))
    if plan.where_node:
        parts.append("subjects selected by: " + describe(plan.where_node))
    return "; ".join(parts) + "."
