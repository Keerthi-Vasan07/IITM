"""Append-only activity log (``storage/audit.jsonl``).

Only events that really happened are recorded - the application never reconstructs history from the
current workbook state.  Each event: ts, source (browser-editor | digital-twin | external-excel | api |
system), action, entity, summary and free-form detail.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path


class AuditLog:
    def __init__(self, storage_dir):
        self.path = Path(storage_dir) / "audit.jsonl"
        self._lock = threading.Lock()

    def add(self, source: str, action: str, summary: str, entity: dict | None = None, **detail) -> dict:
        ev = dict(ts=datetime.now(timezone.utc).isoformat(timespec="milliseconds"), source=source, action=action,
                  summary=summary, entity=entity or {}, detail=detail)
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(json.dumps(ev, ensure_ascii=False, default=str) + "\n")
        return ev

    def list(self, since: str | None = None, until: str | None = None, action: str | None = None,
             source: str | None = None, entity_type: str | None = None, limit: int = 5000) -> list[dict]:
        if not self.path.exists():
            return []
        out = []
        with self._lock:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        for line in lines:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if since and ev["ts"] < since:
                continue
            if until and ev["ts"] > until:
                continue
            if action and not ev["action"].startswith(action):
                continue
            if source and ev["source"] != source:
                continue
            if entity_type and ev.get("entity", {}).get("type") != entity_type:
                continue
            out.append(ev)
        return out[-limit:][::-1]
