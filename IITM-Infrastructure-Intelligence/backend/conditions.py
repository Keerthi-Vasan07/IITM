"""Compile JSON condition trees and relationship steps into Python predicates.

Only operators in OPERATORS_BY_TYPE can be expressed; nothing user-supplied is
ever evaluated as code.  Conditions use TWO-VALUED logic:

* a NULL / missing / non-numeric cell fails eq, gt, gte, lt, lte, between,
  contains, starts_with, ends_with and in;
* ne and not_in are the exact negation of eq / in (so they DO match NULL cells);
* ``not`` is plain boolean negation.  Combine with ``is_not_null`` to exclude
  missing values explicitly.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from . import config
from .schema import OPERATORS_BY_TYPE, OPERATOR_LABELS, field_info
from .util import is_missing, norm_text, to_number

GROUP_OPS = {"and", "or", "not"}
STEP_KEYS_PATH = {"relation", "direction", "to", "filter"}
STEP_KEYS_EXPAND = STEP_KEYS_PATH | {"alias", "from", "required"}
DIRECTIONS = {"forward": "forward", "out": "forward", "reverse": "reverse", "in": "reverse",
              "backward": "reverse"}


class Issues(list):
    def add(self, code, path, message, hint=None):
        item = {"code": code, "path": path, "message": message}
        if hint:
            item["hint"] = hint
        self.append(item)


@dataclass
class Env:
    """Describes the kind of object a condition is evaluated against."""
    ds: Any
    issues: Issues
    access: Any
    etype: str | None                         # entity context type; None => output-row context
    get: Callable[[Any, str], Any]
    ftype: Callable[[str], str | None]
    fnames: Callable[[], list]
    budget: dict = field(default_factory=lambda: {"n": 0})
    label: str = "field"


def entity_env(ds, issues, access, etype, budget=None) -> Env:
    env = Env(ds=ds, issues=issues, access=access, etype=etype,
              get=lambda eid, f: ds.value(eid, f),
              ftype=lambda f: (field_info(ds, etype, f) or {}).get("type"),
              fnames=lambda: ds.all_fields(etype))
    if budget is not None:
        env.budget = budget
    return env


# --------------------------------------------------------------------------
@dataclass
class CStep:
    relation: str
    direction: str
    to: str
    src_type: str
    triple: tuple
    filter_pred: Callable | None = None
    filter_node: dict | None = None
    alias: str | None = None
    from_alias: str | None = None
    required: bool = False

    def describe(self) -> str:
        arrow = "->" if self.direction == "forward" else "<-"
        s = f"{self.src_type} -[{self.relation}]{arrow} {self.to}"
        if self.filter_node:
            s += f" where {describe(self.filter_node)}"
        return s


def _hint_options(ds, cur_type):
    opts = []
    for d in ("forward", "reverse"):
        for (s, r, t) in ds.triples_for(cur_type, None, d):
            opts.append(f"{d} {r} -> {t if d == 'forward' else s}")
    return f"From {cur_type} you can traverse: " + "; ".join(sorted(opts)) if opts else \
        f"{cur_type} has no relationships."


def resolve_step(env: Env, cur_type: str, raw: Any, path: str, allowed_keys: set) -> CStep | None:
    """Resolve {relation?, direction, to?} against the discovered relationship catalogue."""
    ds, issues = env.ds, env.issues
    if not isinstance(raw, dict):
        issues.add("INVALID_STEP", path, "A relationship step must be an object.")
        return None
    bad = set(raw) - allowed_keys
    if bad:
        issues.add("UNKNOWN_KEY", path, f"Unknown step key(s): {sorted(bad)}.",
                   f"Allowed: {sorted(allowed_keys)}")
        return None
    direction = DIRECTIONS.get(str(raw.get("direction", "forward")).lower())
    if direction is None:
        issues.add("INVALID_DIRECTION", path + "/direction",
                   "direction must be 'forward' or 'reverse'.")
        return None
    relation, to = raw.get("relation"), raw.get("to")
    if relation is not None and not isinstance(relation, str):
        issues.add("INVALID_STEP", path + "/relation", "relation must be a string."); return None
    if to is not None and to not in config.ENTITY_FILES:
        issues.add("UNKNOWN_ENTITY", path + "/to", f"Unknown entity type '{to}'.",
                   f"Known: {sorted(config.ENTITY_FILES)}")
        return None
    cands = ds.triples_for(cur_type, relation, direction, to)
    if not cands:
        issues.add("INVALID_RELATIONSHIP_PATH", path,
                   f"No {direction} relationship {relation or '*'} from {cur_type}"
                   f"{' to ' + to if to else ''} exists in the data model.",
                   _hint_options(ds, cur_type))
        return None
    if len(cands) > 1:
        issues.add("AMBIGUOUS_RELATIONSHIP", path,
                   f"{len(cands)} relationships match from {cur_type}; specify 'relation' and/or 'to'.",
                   "; ".join(f"{r} -> {t if direction == 'forward' else s}" for s, r, t in cands))
        return None
    s, r, t = cands[0]
    target = t if direction == "forward" else s
    step = CStep(relation=r, direction=direction, to=target, src_type=cur_type, triple=cands[0])
    if "filter" in raw and raw["filter"] is not None:
        sub = entity_env(ds, issues, env.access, target, env.budget)
        step.filter_pred = compile_node(raw["filter"], sub, path + "/filter", 1)
        step.filter_node = raw["filter"]
    step.alias = raw.get("alias")
    step.from_alias = raw.get("from")
    step.required = bool(raw.get("required", False))
    return step


def walk_steps(ds, eid: str, csteps: list[CStep]) -> list[str]:
    """Distinct entities reached via steps, applying each step's filter."""
    frontier = [eid]
    for st in csteps:
        nxt, seen = [], set()
        for cur in frontier:
            for n in ds.neighbors(cur, st.triple, st.direction):
                if n in seen:
                    continue
                seen.add(n)
                if st.filter_pred is None or st.filter_pred(n):
                    nxt.append(n)
        frontier = nxt
    return frontier


# --------------------------------------------------------------------------
def compile_node(node: Any, env: Env, path: str, depth: int) -> Callable | None:
    issues = env.issues
    if depth > config.LIMITS["max_condition_depth"]:
        issues.add("CONDITION_TOO_DEEP", path, f"Nesting deeper than {config.LIMITS['max_condition_depth']}.")
        return None
    env.budget["n"] += 1
    if env.budget["n"] > config.LIMITS["max_conditions"]:
        issues.add("TOO_MANY_CONDITIONS", path, f"More than {config.LIMITS['max_conditions']} conditions.")
        return None
    if not isinstance(node, dict):
        issues.add("INVALID_CONDITION", path, "A condition must be an object.")
        return None
    if "op" in node and str(node["op"]).lower() in GROUP_OPS:
        return _compile_group(node, env, path, depth)
    if "exists" in node:
        return _compile_exists(node, env, path)
    if "field" in node:
        return _compile_leaf(node, env, path)
    issues.add("INVALID_CONDITION", path,
               "Condition must be a group {op: and|or|not, conditions: [...]}, "
               "a field test {field, op, value} or {exists: {...}}.")
    return None


def _compile_group(node, env, path, depth):
    issues = env.issues
    extra = set(node) - {"op", "conditions"}
    if extra:
        issues.add("UNKNOWN_KEY", path, f"Unknown group key(s): {sorted(extra)}.")
        return None
    op = str(node["op"]).lower()
    conds = node.get("conditions")
    if not isinstance(conds, list) or not conds:
        issues.add("EMPTY_GROUP", path, f"'{op}' group needs a non-empty 'conditions' list.")
        return None
    if op == "not" and len(conds) != 1:
        issues.add("INVALID_NOT", path, "'not' takes exactly one condition (wrap several in an and/or group).")
        return None
    preds = [compile_node(c, env, f"{path}/conditions/{i}", depth + 1) for i, c in enumerate(conds)]
    if any(p is None for p in preds):
        return None
    if op == "and":
        return lambda ctx: all(p(ctx) for p in preds)
    if op == "or":
        return lambda ctx: any(p(ctx) for p in preds)
    return lambda ctx: not preds[0](ctx)


def _compile_exists(node, env, path):
    issues = env.issues
    if env.etype is None:
        issues.add("EXISTS_NOT_ALLOWED", path, "Relationship conditions are not allowed here.")
        return None
    if set(node) - {"exists"}:
        issues.add("UNKNOWN_KEY", path, "An exists condition has only the key 'exists'.")
        return None
    spec = node["exists"]
    if not isinstance(spec, dict) or set(spec) - {"path", "min_count", "max_count"}:
        issues.add("INVALID_EXISTS", path + "/exists", "exists takes {path, min_count?, max_count?}.")
        return None
    steps_raw = spec.get("path")
    if not isinstance(steps_raw, list) or not steps_raw or len(steps_raw) > config.LIMITS["max_steps"]:
        issues.add("INVALID_EXISTS", path + "/exists/path",
                   f"path must be a list of 1..{config.LIMITS['max_steps']} steps.")
        return None
    mx = spec.get("max_count")
    mn = spec.get("min_count", 1 if mx is None else 0)   # "max_count: 0" alone means "has none"
    for nm, v in (("min_count", mn), ("max_count", mx)):
        if v is not None and (not isinstance(v, int) or isinstance(v, bool) or v < 0):
            issues.add("INVALID_EXISTS", f"{path}/exists/{nm}", f"{nm} must be a non-negative integer.")
            return None
    if mx is not None and mn is not None and mx < mn:
        issues.add("INVALID_EXISTS", path + "/exists", "max_count is smaller than min_count.")
        return None
    cur, csteps = env.etype, []
    for i, raw in enumerate(steps_raw):
        st = resolve_step(env, cur, raw, f"{path}/exists/path/{i}", STEP_KEYS_PATH)
        if st is None:
            return None
        csteps.append(st); cur = st.to
    ds = env.ds
    lo = mn if mn is not None else 0

    def pred(eid):
        n = len(walk_steps(ds, eid, csteps))
        return n >= lo and (mx is None or n <= mx)
    return pred


# ---- leaf ----------------------------------------------------------------
def _norm_cell(v, ftype, cs):
    if ftype == "number":
        return to_number(v)
    if ftype == "boolean":
        return v if isinstance(v, bool) else None
    if ftype == "list":
        return [x if cs else norm_text(x) for x in (v or [])]
    return None if is_missing(v) else (str(v).strip() if cs else norm_text(v))


def _compile_leaf(node, env, path):
    issues, ds = env.issues, env.ds
    extra = set(node) - {"field", "op", "value", "case_sensitive"}
    if extra:
        issues.add("UNKNOWN_KEY", path, f"Unknown condition key(s): {sorted(extra)}.")
        return None
    fname, op = node.get("field"), str(node.get("op", "")).lower()
    if not isinstance(fname, str) or fname not in env.fnames():
        known = [u for u in config.KNOWN_UNRECORDED
                 if env.etype == u["entity"] and u["field"] == fname]
        hint = (f"'{fname}' is not recorded: the source workbook column "
                f"'{known[0]['workbook_column']}' contains no values.") if known else \
            f"Available fields: {sorted(env.fnames())}"
        issues.add("FIELD_NOT_FOUND", path + "/field",
                   f"Field '{fname}' does not exist on {env.etype or 'the result'}.", hint)
        return None
    if fname in config.SENSITIVE_FIELDS and not env.access.contacts:
        issues.add("FIELD_RESTRICTED", path + "/field",
                   f"Field '{fname}' contains contact information and requires authorised access.")
        return None
    ftype = env.ftype(fname) or "string"
    if op not in OPERATORS_BY_TYPE.get(ftype, []):
        issues.add("OPERATOR_NOT_ALLOWED", path + "/op",
                   f"Operator '{op}' is not valid for {ftype} field '{fname}'.",
                   f"Allowed: {OPERATORS_BY_TYPE.get(ftype)}")
        return None
    cs = bool(node.get("case_sensitive", False))
    value = node.get("value")
    get = env.get

    if op in ("is_null", "is_not_null"):
        if "value" in node and value is not None:
            issues.add("UNEXPECTED_VALUE", path + "/value", f"'{op}' does not take a value.")
            return None
        want = op == "is_null"
        return lambda ctx: is_missing(get(ctx, fname)) == want

    def conv_one(v, p):
        if ftype == "number":
            n = to_number(v)
            if n is None:
                issues.add("VALUE_NOT_NUMERIC", p, f"'{v}' is not a number (field '{fname}' is numeric).")
            return n
        if ftype == "boolean":
            if not isinstance(v, bool):
                issues.add("VALUE_NOT_BOOLEAN", p, "Value must be true or false.")
                return None
            return v
        if isinstance(v, (dict, list)) or v is None:
            issues.add("INVALID_VALUE", p, "Value must be a scalar.")
            return None
        return str(v).strip() if cs else norm_text(v)

    if op in ("in", "not_in"):
        if not isinstance(value, list) or not value or len(value) > config.LIMITS["max_in_values"]:
            issues.add("INVALID_VALUE", path + "/value",
                       f"'{op}' needs a list of 1..{config.LIMITS['max_in_values']} values.")
            return None
        vals = [conv_one(v, f"{path}/value/{i}") for i, v in enumerate(value)]
        if any(v is None for v in vals):
            return None
        vset = set(vals)
        if ftype == "list":
            return lambda ctx: any(x in vset for x in _norm_cell(get(ctx, fname), ftype, cs))
        return lambda ctx: (_norm_cell(get(ctx, fname), ftype, cs) in vset) == (op == "in")
    if op == "between":
        if not isinstance(value, list) or len(value) != 2:
            issues.add("INVALID_VALUE", path + "/value", "'between' needs [low, high].")
            return None
        lo, hi = conv_one(value[0], path + "/value/0"), conv_one(value[1], path + "/value/1")
        if lo is None or hi is None:
            return None
        if lo > hi:
            issues.add("INVALID_VALUE", path + "/value", "'between' low is greater than high.")
            return None

        def pred(ctx):
            c = _norm_cell(get(ctx, fname), ftype, cs)
            return c is not None and lo <= c <= hi
        return pred
    # single-value operators
    if value is None:
        issues.add("MISSING_VALUE", path + "/value", f"'{op}' needs a value.")
        return None
    v = conv_one(value, path + "/value")
    if v is None:
        return None
    if ftype == "list":                       # only 'contains' reaches here
        return lambda ctx: v in _norm_cell(get(ctx, fname), ftype, cs)

    def cell(ctx):
        return _norm_cell(get(ctx, fname), ftype, cs)
    table = {
        "eq": lambda c: c is not None and c == v,
        "ne": lambda c: not (c is not None and c == v),
        "contains": lambda c: c is not None and v in c,
        "starts_with": lambda c: c is not None and c.startswith(v),
        "ends_with": lambda c: c is not None and c.endswith(v),
        "gt": lambda c: c is not None and c > v,
        "gte": lambda c: c is not None and c >= v,
        "lt": lambda c: c is not None and c < v,
        "lte": lambda c: c is not None and c <= v,
    }
    fn = table[op]
    return lambda ctx: fn(cell(ctx))


# --------------------------------------------------------------------------
def describe(node) -> str:
    """Human-readable rendering of a condition tree (for calculation-scope text)."""
    if not isinstance(node, dict):
        return "?"
    if "op" in node and str(node["op"]).lower() in GROUP_OPS:
        op = str(node["op"]).lower()
        parts = [describe(c) for c in node.get("conditions", [])]
        if op == "not":
            return f"NOT ({parts[0] if parts else ''})"
        return "(" + f" {op.upper()} ".join(parts) + ")"
    if "exists" in node:
        e = node["exists"]
        chain = " -> ".join(
            f"{s.get('relation', '*')}{'' if s.get('direction', 'forward') == 'forward' else ' (reverse)'}"
            f"{' ' + s['to'] if s.get('to') else ''}"
            f"{' [' + describe(s['filter']) + ']' if s.get('filter') else ''}"
            for s in e.get("path", []))
        mx = e.get("max_count"); mn = e.get("min_count", 1 if mx is None else 0)
        card = f"at least {mn}" if mx is None else (f"exactly {mn}" if mx == mn else f"{mn}..{mx}")
        return f"has {card} related via {chain}"
    f, op, v = node.get("field"), str(node.get("op", "")).lower(), node.get("value")
    label = OPERATOR_LABELS.get(op, op)
    return f"{f} {label}" if op in ("is_null", "is_not_null") else f"{f} {label} {v!r}"
