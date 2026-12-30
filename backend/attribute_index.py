"""Dynamic Attribute Index for fast O(1) exact and token-assisted partial node lookups.

Design invariants:
  - JSON (and SQLite snapshots) remain the single source of truth; the index is derived.
  - Dynamically inspects every scalar / list-of-scalar attribute on every node record,
    including nested ``attributes`` dicts and any newly added entity types or fields.
  - Supports multiple nodes sharing the same attribute value without overwriting.
  - Thread-safe incremental updates (create, update, delete) as well as atomic full rebuilds.
"""
from __future__ import annotations

import re
import sys
import threading
from collections import defaultdict
from typing import Any, Iterable

from .util import alnum_key, is_missing, natural_key, norm_text

DEFAULT_EXCLUDED_FIELDS = frozenset({
    "source_sheet",
    "positions",
    "battery_banks",
    "date",
})
MAX_INDEXED_VALUE_LEN = 512
_MOBILE_FIELDS = frozenset({"mobile_no", "mobile", "phone", "alternate_contact"})
_EMAIL_FIELDS = frozenset({"email", "mail_id", "mail"})
_TOKEN_RE = re.compile(r"[a-z0-9@._+-]+", re.I)


def _normalize_mobile(val: str) -> list[str]:
    """Return normalized mobile variants (stripped + digits-only + last-10-digits)."""
    raw = norm_text(val)
    if not raw:
        return []
    digits = re.sub(r"\D+", "", raw)
    out = [raw]
    if digits and digits != raw:
        out.append(digits)
    if len(digits) > 10 and digits.startswith("91"):
        out.append(digits[-10:])
    return list(dict.fromkeys(out))


def _normalize_value(field: str, val: Any) -> list[str]:
    """Extract normalized index keys for a scalar value without mutating original data."""
    if is_missing(val) or isinstance(val, (bool, dict)):
        return []
    s = str(val).strip()
    if not s or len(s) > MAX_INDEXED_VALUE_LEN:
        return []
    fl = field.lower()
    if fl in _EMAIL_FIELDS or ("@" in s and " " not in s):
        return [s.casefold()]
    if fl in _MOBILE_FIELDS:
        return _normalize_mobile(s)
    nv = norm_text(s)
    return [nv] if nv else []


def _extract_fields(record: dict) -> Iterable[tuple[str, Any]]:
    """Yield (field_name, value) pairs dynamically from a node record.

    Supports both flat records (``data/*.json``) and ``{"id": ..., "attributes": {...}}`` shapes.
    """
    for k, v in record.items():
        if k == "attributes" and isinstance(v, dict):
            for ak, av in v.items():
                yield str(ak), av
        else:
            yield str(k), v


class AttributeIndex:
    """In-memory dynamic attribute hash index with incremental CRUD & thread safety."""

    def __init__(
        self,
        records: dict[str, dict] | None = None,
        type_of: dict[str, str] | None = None,
        excluded_fields: Iterable[str] | None = None,
    ):
        self._lock = threading.RLock()
        self.excluded_fields = set(DEFAULT_EXCLUDED_FIELDS)
        if excluded_fields:
            self.excluded_fields.update(excluded_fields)

        self.id_index: dict[str, str] = {}
        self.by_attr: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
        self.global_exact: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
        self.alnum_index: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
        self.token_index: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
        self._node_entries: dict[str, list[tuple[str, str, str, list[str]]]] = {}
        self._type_of: dict[str, str] = dict(type_of or {})
        self.total_indexed_values = 0

        if records:
            self.rebuild(records, type_of)

    def rebuild(self, records: dict[str, dict], type_of: dict[str, str] | None = None) -> None:
        """Atomically rebuild all indexes from ``records`` in O(A) time."""
        new_id: dict[str, str] = {}
        new_by_attr: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
        new_exact: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
        new_alnum: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
        new_token: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
        new_entries: dict[str, list[tuple[str, str, str, list[str]]]] = {}
        total = 0

        for eid, rec in records.items():
            if not isinstance(rec, dict):
                continue
            entries = self._build_entries_for_node(eid, rec)
            new_entries[eid] = entries
            new_id[norm_text(eid)] = eid
            for field, norm_val, ak, tokens in entries:
                new_by_attr[field][norm_val].add(eid)
                new_exact[norm_val][eid].add(field)
                if ak:
                    new_alnum[ak][eid].add(field)
                for tok in tokens:
                    new_token[tok][eid].add(field)
                total += 1

        with self._lock:
            self.id_index = new_id
            self.by_attr = new_by_attr
            self.global_exact = new_exact
            self.alnum_index = new_alnum
            self.token_index = new_token
            self._node_entries = new_entries
            self._type_of = dict(type_of or self._type_of)
            self.total_indexed_values = total

    def _build_entries_for_node(self, eid: str, rec: dict) -> list[tuple[str, str, str, list[str]]]:
        entries: list[tuple[str, str, str, list[str]]] = []
        for field, raw_val in _extract_fields(rec):
            if field in self.excluded_fields:
                continue
            vals = raw_val if isinstance(raw_val, list) else [raw_val]
            for item in vals:
                for nv in _normalize_value(field, item):
                    ak = alnum_key(nv)
                    toks = list({t.lower() for t in _TOKEN_RE.findall(nv) if len(t) >= 2})
                    entries.append((field, nv, ak, toks))
        return entries

    # ------------------------------------------------------------------ incremental CRUD
    def index_node(self, eid: str, record: dict, etype: str | None = None) -> None:
        """Index a newly created node or replace an existing node's indexed values."""
        entries = self._build_entries_for_node(eid, record)
        with self._lock:
            if eid in self._node_entries:
                self._remove_locked(eid)
            if etype:
                self._type_of[eid] = etype
            self.id_index[norm_text(eid)] = eid
            self._node_entries[eid] = entries
            for field, nv, ak, toks in entries:
                self.by_attr[field][nv].add(eid)
                self.global_exact[nv][eid].add(field)
                if ak:
                    self.alnum_index[ak][eid].add(field)
                for tok in toks:
                    self.token_index[tok][eid].add(field)
                self.total_indexed_values += 1

    def update_node(self, eid: str, new_record: dict, etype: str | None = None) -> None:
        """Incrementally update a node's indexed attributes (removes old, inserts new)."""
        self.index_node(eid, new_record, etype=etype)

    def remove_node(self, eid: str) -> None:
        """Remove all indexed entries for a deleted node and prune empty buckets."""
        with self._lock:
            self._remove_locked(eid)
            self._type_of.pop(eid, None)

    def _remove_locked(self, eid: str) -> None:
        self.id_index.pop(norm_text(eid), None)
        old_entries = self._node_entries.pop(eid, [])
        for field, nv, ak, toks in old_entries:
            self.total_indexed_values = max(0, self.total_indexed_values - 1)
            fmap = self.by_attr.get(field)
            if fmap and nv in fmap:
                fmap[nv].discard(eid)
                if not fmap[nv]:
                    del fmap[nv]
                if not fmap:
                    del self.by_attr[field]
            gmap = self.global_exact.get(nv)
            if gmap and eid in gmap:
                del gmap[eid]
                if not gmap:
                    del self.global_exact[nv]
            if ak and ak in self.alnum_index:
                self.alnum_index[ak].pop(eid, None)
                if not self.alnum_index[ak]:
                    del self.alnum_index[ak]
            for tok in toks:
                tmap = self.token_index.get(tok)
                if tmap and eid in tmap:
                    del tmap[eid]
                    if not tmap[eid if False else tok]:
                        pass
                if tmap is not None and not tmap:
                    del self.token_index[tok]

    # ------------------------------------------------------------------ lookups
    def lookup_exact(self, query: str, field: str | None = None, entity_types: set[str] | None = None) -> dict[str, set[str]]:
        """O(1) hash lookup for an exact attribute value (optionally restricted to ``field``)."""
        nq = norm_text(query)
        if not nq:
            return {}
        with self._lock:
            out: dict[str, set[str]] = {}
            if field:
                for eid in self.by_attr.get(field, {}).get(nq, ()):
                    if not entity_types or self._type_of.get(eid) in entity_types:
                        out.setdefault(eid, set()).add(field)
            else:
                for eid, fields in self.global_exact.get(nq, {}).items():
                    if not entity_types or self._type_of.get(eid) in entity_types:
                        out[eid] = set(fields)
            return out

    def lookup(self, query: str, entity_types: set[str] | None = None, allowed_fields: dict[str, set[str]] | None = None) -> tuple[str | None, dict[str, set[str]]]:
        """Tiered lookup using the attribute index:
          1. id          (O(1))
          2. exact       (O(1))
          3. normalized  (O(1) alnum)
          4. partial     (prefix/token-filtered candidate set)
        """
        q = (query or "").strip()
        if not q:
            return None, {}
        nq = norm_text(q)
        aq = alnum_key(q)

        def _filter(raw: dict[str, set[str]]) -> dict[str, set[str]]:
            out: dict[str, set[str]] = {}
            for eid, fields in raw.items():
                et = self._type_of.get(eid)
                if entity_types and et not in entity_types:
                    continue
                if allowed_fields is not None:
                    fset = fields & allowed_fields.get(et, set())
                    if not fset:
                        continue
                    out[eid] = fset
                else:
                    out[eid] = set(fields)
            return out

        with self._lock:
            # 1. Exact ID
            if nq in self.id_index:
                eid = self.id_index[nq]
                et = self._type_of.get(eid)
                if not entity_types or et in entity_types:
                    return "id", {eid: {"id"}}

            # 2. Exact attribute match (O(1))
            if nq in self.global_exact:
                hits = _filter(self.global_exact[nq])
                if hits:
                    return "exact", hits

            # 3. Normalized alphanumeric exact match (O(1))
            if aq and aq in self.alnum_index:
                hits = _filter(self.alnum_index[aq])
                if hits:
                    return "normalized", hits

            # 4. Partial / prefix match via token index + value substring check
            qtoks = [t.lower() for t in _TOKEN_RE.findall(nq) if len(t) >= 2]
            candidates: set[str] = set()
            if qtoks:
                for tok, eid_map in self.token_index.items():
                    if any(qt in tok for qt in qtoks):
                        candidates.update(eid_map.keys())
            else:
                candidates.update(self._node_entries.keys())

            partial: dict[str, set[str]] = {}
            for eid in candidates:
                et = self._type_of.get(eid)
                if entity_types and et not in entity_types:
                    continue
                allow = allowed_fields.get(et) if allowed_fields is not None else None
                for field, nv, _, _ in self._node_entries.get(eid, ()):
                    if allow is not None and field not in allow:
                        continue
                    if nq in nv:
                        partial.setdefault(eid, set()).add(field)
            if partial:
                return "partial", partial

        return None, {}

    def stats(self) -> dict:
        with self._lock:
            return dict(
                total_nodes=len(self._node_entries),
                total_indexed_attributes=self.total_indexed_values,
                indexed_fields=sorted(self.by_attr.keys()),
                excluded_fields=sorted(self.excluded_fields),
                approx_memory_bytes=(
                    sys.getsizeof(self.global_exact)
                    + sys.getsizeof(self.by_attr)
                    + sys.getsizeof(self.token_index)
                    + sys.getsizeof(self._node_entries)
                ),
            )
