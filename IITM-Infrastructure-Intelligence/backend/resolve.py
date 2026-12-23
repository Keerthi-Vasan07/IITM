"""Entity resolution: turn user text (ID, machine number, hostname, IP, name...)
into entity IDs, reporting ambiguity explicitly.  Resolution only *matches* text;
it never merges records.

Match tiers (first tier that yields any result wins):
  1. id          - exact entity ID (case-insensitive)
  2. exact       - exact value of an identifier field (case/whitespace-insensitive)
  3. normalized  - equal after removing punctuation/spaces ('Prof.Sarith' == 'Prof Sarith')
  4. partial     - substring of an identifier field
Status: 'unique' (one entity), 'ambiguous' (several), 'none'.
"""
from __future__ import annotations

from . import config
from .util import alnum_key, is_missing, natural_key, norm_text


def _identifier_fields(ds, etype, access):
    fields = ["id"] + [f for f in config.ENTITY_FILES[etype]["identifiers"]
                       if f in ds.field_order[etype]]
    return [f for f in fields if access.contacts or f not in config.SENSITIVE_FIELDS]


def _values(ds, eid, f):
    v = ds.records[eid].get(f)
    if isinstance(v, list):
        return [str(x) for x in v if not is_missing(x)]
    return [] if is_missing(v) else [str(v)]


def resolve(ds, text: str, access, entity_types=None) -> dict:
    q = (text or "").strip()
    types = [t for t in (entity_types or list(config.ENTITY_FILES)) if t in config.ENTITY_FILES]
    result = dict(query=q, status="none", match_type=None, matches=[])
    if not q:
        return result
    nq, aq = norm_text(q), alnum_key(q)
    tiers = {"id": {}, "exact": {}, "normalized": {}, "partial": {}}
    for etype in types:
        fields = _identifier_fields(ds, etype, access)
        for eid in ds.ids_by_type[etype]:
            for f in fields:
                for val in _values(ds, eid, f):
                    nv = norm_text(val)
                    if f == "id" and nv == nq:
                        tiers["id"].setdefault(eid, set()).add(f)
                    elif nv == nq:
                        tiers["exact"].setdefault(eid, set()).add(f)
                    elif aq and alnum_key(val) == aq:
                        tiers["normalized"].setdefault(eid, set()).add(f)
                    elif nq in nv:
                        tiers["partial"].setdefault(eid, set()).add(f)
    for tier in ("id", "exact", "normalized", "partial"):
        if tiers[tier]:
            ids = sorted(tiers[tier], key=natural_key)
            result["match_type"] = tier
            result["matches"] = [dict(ds.ref(i), matched_fields=sorted(tiers[tier][i]),
                                      match_type=tier) for i in ids]
            result["status"] = "unique" if len(ids) == 1 else "ambiguous"
            return result
    return result
