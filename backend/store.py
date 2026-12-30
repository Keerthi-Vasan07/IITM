"""Caches the parsed Dataset (rebuilt only when the JSON files change) and query results."""
from __future__ import annotations

import contextlib
import hashlib
import json
import threading
import time
from collections import OrderedDict
from pathlib import Path

from . import config
from .dataset import Dataset


class DataStore:
    def __init__(self, data_dir, check_interval=1.0, cache_size=256):
        self.data_dir = Path(data_dir)
        self._lock = threading.RLock()
        self._ds: Dataset | None = None
        self._sig = None
        self._checked = 0.0
        self._interval = check_interval
        self._results: OrderedDict = OrderedDict()
        self._cache_size = cache_size
        self.loads = 0                       # how many times the graph was (re)built

    @contextlib.contextmanager
    def exclusive(self):
        """Block readers while generated files are being swapped."""
        with self._lock:
            yield

    def _signature(self):
        names = [m["file"] for m in config.ENTITY_FILES.values()] + [config.EDGE_FILE, "attributes.json", "entity_types.json"]
        sig = []
        for n in names:
            p = self.data_dir / n
            sig.append((n, p.stat().st_mtime_ns, p.stat().st_size) if p.exists() else (n, None, None))
        return tuple(sig)

    def get(self) -> Dataset:
        with self._lock:
            now = time.monotonic()
            if self._ds is None or now - self._checked >= self._interval:
                self._checked = now
                sig = self._signature()
                if self._ds is None or sig != self._sig:
                    self._ds = Dataset(self.data_dir)
                    self._sig = sig
                    self._results.clear()
                    self.loads += 1
            return self._ds

    def reload(self) -> Dataset:
        with self._lock:
            self._ds = Dataset(self.data_dir)
            self._sig = self._signature()
            self._results.clear()
            self.loads += 1
            return self._ds

    def index_upsert(self, eid: str, record: dict, etype: str | None = None) -> None:
        """Incrementally update the active AttributeIndex and invalidate cached search results."""
        with self._lock:
            if self._ds is not None and hasattr(self._ds, "attr_index"):
                self._ds.records[eid] = record
                if etype:
                    self._ds.type_of[eid] = etype
                self._ds.attr_index.update_node(eid, record, etype=etype)
            self._results.clear()

    def index_delete(self, eid: str) -> None:
        """Incrementally remove a deleted node from the active AttributeIndex."""
        with self._lock:
            if self._ds is not None and hasattr(self._ds, "attr_index"):
                self._ds.attr_index.remove_node(eid)
            self._results.clear()

    # ---- result cache (valid for one data version) ----
    @staticmethod
    def spec_hash(spec) -> str:
        return hashlib.sha1(json.dumps(spec, sort_keys=True, default=str).encode()).hexdigest()[:16]

    def cached(self, key, compute):
        with self._lock:
            if key in self._results:
                self._results.move_to_end(key)
                return self._results[key], True
        value = compute()
        with self._lock:
            self._results[key] = value
            while len(self._results) > self._cache_size:
                self._results.popitem(last=False)
        return value, False
