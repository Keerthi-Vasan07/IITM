"""Persistence for saved queries and query history (JSON files, atomic writes)."""
from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import config


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class QueryStorage:
    def __init__(self, directory):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._saved_f = self.dir / "saved_queries.json"
        self._hist_f = self.dir / "query_history.json"

    def _read(self, p):
        if not p.exists():
            return []
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except json.JSONDecodeError:
            return []

    def _write(self, p, data):
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        os.replace(tmp, p)

    # ---- saved queries -------------------------------------------------------
    def list_saved(self):
        with self._lock:
            return sorted(self._read(self._saved_f), key=lambda q: q["updated_at"], reverse=True)

    def get_saved(self, qid):
        with self._lock:
            return next((q for q in self._read(self._saved_f) if q["id"] == qid), None)

    def save(self, name, spec, description="", qid=None):
        with self._lock:
            items = self._read(self._saved_f)
            if qid:
                q = next((x for x in items if x["id"] == qid), None)
                if q is None:
                    return None
                q.update(name=name, spec=spec, description=description, updated_at=_now())
            else:
                if len(items) >= config.LIMITS["max_saved_queries"]:
                    raise ValueError("Saved query limit reached.")
                q = dict(id=uuid.uuid4().hex[:12], name=name, description=description, spec=spec,
                         created_at=_now(), updated_at=_now(), last_run_at=None, run_count=0)
                items.append(q)
            self._write(self._saved_f, items)
            return q

    def delete_saved(self, qid):
        with self._lock:
            items = self._read(self._saved_f)
            kept = [q for q in items if q["id"] != qid]
            if len(kept) == len(items):
                return False
            self._write(self._saved_f, kept)
            return True

    def touch_saved(self, qid):
        with self._lock:
            items = self._read(self._saved_f)
            for q in items:
                if q["id"] == qid:
                    q["last_run_at"] = _now(); q["run_count"] = q.get("run_count", 0) + 1
                    self._write(self._saved_f, items)
                    return

    # ---- history ---------------------------------------------------------------
    def list_history(self):
        with self._lock:
            return list(reversed(self._read(self._hist_f)))

    def add_history(self, spec, status, rows, elapsed_ms, spec_hash):
        with self._lock:
            items = self._read(self._hist_f)
            items.append(dict(id=uuid.uuid4().hex[:12], ran_at=_now(), title=spec.get("title") or
                              f"{spec.get('from', {}).get('entity', '?')} query", spec=spec, status=status,
                              rows=rows, elapsed_ms=elapsed_ms, spec_hash=spec_hash))
            self._write(self._hist_f, items[-config.LIMITS["max_history"]:])

    def clear_history(self):
        with self._lock:
            self._write(self._hist_f, [])
