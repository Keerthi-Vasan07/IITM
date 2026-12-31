"""Independent SQLite persistent database for IITM Infrastructure Intelligence.

The database is the application's single source of truth at runtime — no Excel workbook is required.
It stores:
  - entities       (stable ID, type, display label, full JSON attributes including dynamic fields)
  - edges          (directed typed relationships between entity IDs)
  - entity_types   (metadata for built-in and administrator-defined entity types)
  - attribute_defs (metadata for built-in and administrator-defined dynamic attributes)
  - floor_config   (3D arena dimensions, grid and wall settings)
  - zones          (interactive floor partition polygons, tile settings, wall settings, RAC links)
  - rack_layouts   (3D floor placement per RAC, independent of inventory)
  - audit_events   (append-only history of real operations performed in the platform)
  - saved_queries  (saved Query Builder specs)
  - query_history  (recent executed query specs)
  - app_meta       (data_version, schema_version, import provenance)

After every mutation, ``sync_json()`` atomically refreshes the lightweight JSON snapshot files in
``data/`` so the existing indexed in-memory graph engine (``DataStore`` / ``Dataset``) stays 100%
consistent with zero extra overhead.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import sqlite3
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import config
from .logging_config import get_logger, log_perf, now_ms

_db_log = get_logger("DATABASE")
_json_log = get_logger("JSON")

try:
    import msvcrt  # type: ignore[import-not-found]
except ImportError:
    msvcrt = None
try:
    import fcntl  # type: ignore[import-not-found]
except ImportError:
    fcntl = None

_FILE_LOCKS_GUARD = threading.Lock()
_FILE_LOCKS: dict[str, threading.RLock] = {}
_WRITTEN_HASHES: dict[str, str] = {}
_TRANSIENT_WINERRORS = {5, 32, 33}  # ACCESS_DENIED, SHARING_VIOLATION, LOCK_VIOLATION


def _get_file_lock(path: Path) -> threading.RLock:
    key = os.path.normcase(str(path.resolve()))
    with _FILE_LOCKS_GUARD:
        lock = _FILE_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _FILE_LOCKS[key] = lock
        return lock


@contextmanager
def _cross_process_lock(lock_path: Path, timeout: float = 10.0):
    """Advisory cross-process file lock (msvcrt on Windows, fcntl on POSIX)."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    fh = open(lock_path, "a+b")
    locked = False
    try:
        while True:
            try:
                if msvcrt is not None:
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                elif fcntl is not None:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Timed out acquiring file lock: {lock_path}")
                time.sleep(0.01 + random.uniform(0, 0.015))
        yield
    finally:
        if locked:
            try:
                if msvcrt is not None:
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                elif fcntl is not None:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        fh.close()

SCHEMA_VERSION = 1
DEFAULT_DB_NAME = "iitm.db"

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS app_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS entities (
    id          TEXT PRIMARY KEY,
    entity_type TEXT NOT NULL,
    display     TEXT NOT NULL DEFAULT '',
    data        TEXT NOT NULL DEFAULT '{}',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_entities_type ON entities(entity_type);
CREATE INDEX IF NOT EXISTS idx_entities_display ON entities(display);

CREATE TABLE IF NOT EXISTS edges (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    src      TEXT NOT NULL,
    relation TEXT NOT NULL,
    dst      TEXT NOT NULL,
    props    TEXT NOT NULL DEFAULT '{}',
    UNIQUE(src, relation, dst)
);
CREATE INDEX IF NOT EXISTS idx_edges_src ON edges(src);
CREATE INDEX IF NOT EXISTS idx_edges_dst ON edges(dst);
CREATE INDEX IF NOT EXISTS idx_edges_rel ON edges(relation);

CREATE TABLE IF NOT EXISTS entity_types (
    name       TEXT PRIMARY KEY,
    label      TEXT NOT NULL,
    file_name  TEXT NOT NULL,
    prefix     TEXT NOT NULL,
    meta       TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS attribute_defs (
    entity_type TEXT NOT NULL,
    name        TEXT NOT NULL,
    meta        TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY(entity_type, name)
);

CREATE TABLE IF NOT EXISTS floor_config (
    id     INTEGER PRIMARY KEY CHECK (id = 1),
    config TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS zones (
    id         TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    data       TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS custom_walls (
    id         TEXT PRIMARY KEY,
    data       TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rack_layouts (
    rac_id   TEXT PRIMARY KEY,
    x        REAL NOT NULL DEFAULT 0,
    z        REAL NOT NULL DEFAULT 0,
    rotation INTEGER NOT NULL DEFAULT 0,
    placed   INTEGER NOT NULL DEFAULT 0,
    zone_id  TEXT
);
CREATE INDEX IF NOT EXISTS idx_rack_layouts_zone ON rack_layouts(zone_id);

CREATE TABLE IF NOT EXISTS rac_placements (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    rac_id            TEXT NOT NULL UNIQUE,
    floor_id          TEXT NOT NULL DEFAULT 'FLOOR-1',
    zone_id           TEXT,
    position_x        REAL NOT NULL DEFAULT 0.0,
    position_y        REAL NOT NULL DEFAULT 0.0,
    position_z        REAL NOT NULL DEFAULT 0.0,
    rotation_x        REAL NOT NULL DEFAULT 0.0,
    rotation_y        REAL NOT NULL DEFAULT 0.0,
    rotation_z        REAL NOT NULL DEFAULT 0.0,
    scale_x           REAL NOT NULL DEFAULT 1.0,
    scale_y           REAL NOT NULL DEFAULT 1.0,
    scale_z           REAL NOT NULL DEFAULT 1.0,
    coordinate_system TEXT NOT NULL DEFAULT 'threejs-y-up-meters',
    is_placed         INTEGER NOT NULL DEFAULT 0,
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    FOREIGN KEY (zone_id) REFERENCES zones(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_rac_placements_zone ON rac_placements(zone_id);
CREATE INDEX IF NOT EXISTS idx_rac_placements_floor ON rac_placements(floor_id);

CREATE TABLE IF NOT EXISTS audit_events (
    id          TEXT PRIMARY KEY,
    ts          TEXT NOT NULL,
    source      TEXT NOT NULL,
    action      TEXT NOT NULL,
    summary     TEXT NOT NULL,
    entity_type TEXT,
    entity_id   TEXT,
    detail      TEXT
);
CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_events(ts);

CREATE TABLE IF NOT EXISTS saved_queries (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    spec        TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    last_run    TEXT
);

CREATE TABLE IF NOT EXISTS query_history (
    id         TEXT PRIMARY KEY,
    ts         TEXT NOT NULL,
    spec       TEXT NOT NULL,
    spec_hash  TEXT NOT NULL,
    status     TEXT NOT NULL,
    total_rows INTEGER,
    elapsed_ms REAL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _atomic_write_json(path: Path, obj, *, max_retries: int = 10) -> bool:
    """Thread-safe, cross-process-safe atomic JSON write for Windows & POSIX.

    Returns True if the file was written, or False if skipped because its content is unchanged.
    Raises the underlying OSError/PermissionError after bounded retries if replacement fails.
    """
    t0 = now_ms()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(obj, indent=2, ensure_ascii=False)).encode("utf-8")
    digest = hashlib.sha1(payload).hexdigest()
    key = os.path.normcase(str(path.resolve()))
    lock = _get_file_lock(path)
    lock_file = path.parent / f".{path.name}.lock"

    with lock:
        # Fast path: skip if unchanged on disk (avoids temp files & Windows locking contention).
        if _WRITTEN_HASHES.get(key) == digest and path.exists():
            _json_log.debug("%s unchanged (cache hash match), write skipped", path.name)
            return False
        if path.exists():
            try:
                existing_digest = hashlib.sha1(path.read_bytes()).hexdigest()
                if existing_digest == digest:
                    _WRITTEN_HASHES[key] = digest
                    _json_log.debug("%s unchanged (disk hash match), write skipped", path.name)
                    return False
            except OSError:
                pass

        with _cross_process_lock(lock_file):
            tmp_path: str | None = None
            try:
                fd, tmp_path = tempfile.mkstemp(
                    dir=str(path.parent),
                    prefix=f".{path.name}.",
                    suffix=".tmp",
                )
                with os.fdopen(fd, "wb") as fh:
                    fh.write(payload)
                    fh.flush()
                    os.fsync(fh.fileno())
                _json_log.debug("%s temporary file created: %s (%d bytes)", path.name, os.path.basename(tmp_path), len(payload))

                # Bounded retry loop for transient Windows PermissionError / sharing violations.
                last_exc: Exception | None = None
                for attempt in range(1, max_retries + 1):
                    try:
                        os.replace(tmp_path, path)
                        tmp_path = None  # replaced successfully; nothing to clean up
                        break
                    except PermissionError as exc:
                        last_exc = exc
                        winerr = getattr(exc, "winerror", None)
                        if attempt < max_retries and (winerr is None or winerr in _TRANSIENT_WINERRORS):
                            delay = min(0.5, 0.02 * (1.7 ** (attempt - 1))) + random.uniform(0, 0.015)
                            _json_log.warning(
                                "%s replace retry %d/%d after %s (winerror=%s), sleeping %.3fs",
                                path.name, attempt, max_retries, type(exc).__name__, winerr, delay,
                            )
                            time.sleep(delay)
                            continue
                        raise
                    except OSError as exc:
                        last_exc = exc
                        winerr = getattr(exc, "winerror", None)
                        if attempt < max_retries and winerr in _TRANSIENT_WINERRORS:
                            delay = min(0.5, 0.02 * (1.7 ** (attempt - 1))) + random.uniform(0, 0.015)
                            _json_log.warning(
                                "%s replace retry %d/%d after OSError (winerror=%s), sleeping %.3fs",
                                path.name, attempt, max_retries, winerr, delay,
                            )
                            time.sleep(delay)
                            continue
                        raise
                if tmp_path is not None and last_exc is not None:
                    raise last_exc

                _WRITTEN_HASHES[key] = digest
                log_perf(f"JSON {path.name}", now_ms() - t0, f"bytes={len(payload)}")
                return True
            except Exception:
                _json_log.exception("%s atomic write FAILED after %.1fms", path.name, now_ms() - t0)
                raise
            finally:
                if tmp_path and os.path.exists(tmp_path):
                    try:
                        os.unlink(tmp_path)
                    except OSError:
                        _json_log.warning("Could not remove temporary file %s", tmp_path)


class Database:
    """Thread-safe SQLite database wrapper for the independent platform."""

    def __init__(self, db_path: str | Path, data_dir: str | Path | None = None):
        self.path = Path(db_path)
        self.data_dir = Path(data_dir) if data_dir else None
        self._lock = threading.RLock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=30, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=OFF")
        return conn

    @contextmanager
    def tx(self):
        with self._lock:
            conn = self._connect()
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _init_schema(self) -> None:
        with self.tx() as conn:
            conn.executescript(_SCHEMA_SQL)
            conn.execute(
                "INSERT OR IGNORE INTO app_meta(key, value) VALUES('schema_version', ?)",
                (str(SCHEMA_VERSION),),
            )
            # Safe, idempotent backfill from legacy rack_layouts -> rac_placements.
            # Never overwrites existing rac_placements records.
            now = _now()
            conn.execute(
                "INSERT OR IGNORE INTO rac_placements("
                "  rac_id, floor_id, zone_id, position_x, position_y, position_z, "
                "  rotation_x, rotation_y, rotation_z, scale_x, scale_y, scale_z, "
                "  coordinate_system, is_placed, created_at, updated_at"
                ") "
                "SELECT rac_id, 'FLOOR-1', zone_id, x, 0.0, z, "
                "       0.0, rotation, 0.0, 1.0, 1.0, 1.0, "
                "       'threejs-y-up-meters', placed, ?, ? "
                "FROM rack_layouts",
                (now, now),
            )

    # ------------------------------------------------------------------ meta
    def get_meta(self, key: str, default: str | None = None) -> str | None:
        with self.tx() as conn:
            row = conn.execute("SELECT value FROM app_meta WHERE key=?", (key,)).fetchone()
            return row["value"] if row else default

    def set_meta(self, key: str, value: str) -> None:
        with self.tx() as conn:
            conn.execute(
                "INSERT INTO app_meta(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, str(value)),
            )

    def info(self) -> dict:
        with self.tx() as conn:
            counts = {
                r["entity_type"]: r["cnt"]
                for r in conn.execute("SELECT entity_type, COUNT(*) AS cnt FROM entities GROUP BY entity_type").fetchall()
            }
            edge_count = conn.execute("SELECT COUNT(*) AS cnt FROM edges").fetchone()["cnt"]
            zone_count = conn.execute("SELECT COUNT(*) AS cnt FROM zones").fetchone()["cnt"]
            attr_count = conn.execute("SELECT COUNT(*) AS cnt FROM attribute_defs").fetchone()["cnt"]
            meta = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM app_meta").fetchall()}
        return dict(
            engine="sqlite",
            path=str(self.path),
            exists=self.path.exists(),
            size_bytes=self.path.stat().st_size if self.path.exists() else 0,
            schema_version=int(meta.get("schema_version", SCHEMA_VERSION)),
            data_version=meta.get("data_version", ""),
            imported_from=meta.get("imported_from"),
            imported_at=meta.get("imported_at"),
            counts=counts,
            total_entities=sum(counts.values()),
            edges=edge_count,
            zones=zone_count,
            dynamic_attributes=attr_count,
        )

    def is_populated(self) -> bool:
        with self.tx() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM entities").fetchone()
            return bool(row and row["cnt"] > 0)

    # ------------------------------------------------------------------ bootstrap from data/*.json
    def bootstrap_from_json(self, data_dir: str | Path, force: bool = False) -> dict:
        """Seed SQLite from existing JSON files (used once if DB is empty)."""
        dpath = Path(data_dir)
        if not force and self.is_populated():
            return dict(skipped=True, reason="database already populated")
        if not dpath.exists():
            return dict(skipped=True, reason="data directory missing")

        now = _now()
        inserted = 0
        edge_inserted = 0
        with self.tx() as conn:
            if force:
                conn.execute("DELETE FROM edges")
                conn.execute("DELETE FROM entities")
                conn.execute("DELETE FROM attribute_defs")
                conn.execute("DELETE FROM entity_types")

            for etype, meta in config.ENTITY_FILES.items():
                fpath = dpath / meta["file"]
                if not fpath.exists():
                    continue
                records = json.loads(fpath.read_text(encoding="utf-8"))
                if not isinstance(records, list):
                    continue
                for rec in records:
                    rid = rec.get("id")
                    if not rid:
                        continue
                    disp = _display_for(etype, rec)
                    conn.execute(
                        "INSERT OR REPLACE INTO entities(id, entity_type, display, data, created_at, updated_at) "
                        "VALUES(?, ?, ?, ?, ?, ?)",
                        (rid, etype, disp, json.dumps(rec, ensure_ascii=False), now, now),
                    )
                    inserted += 1

            ep = dpath / config.EDGE_FILE
            if ep.exists():
                raw_edges = json.loads(ep.read_text(encoding="utf-8"))
                for e in raw_edges:
                    src = e.get("source") or e.get("from")
                    rel = e.get("relation") or e.get("type")
                    dst = e.get("target") or e.get("to")
                    if not (src and rel and dst):
                        continue
                    props = {k: v for k, v in e.items() if k not in ("source", "target", "from", "type", "relation", "to")}
                    conn.execute(
                        "INSERT OR IGNORE INTO edges(src, relation, dst, props) VALUES(?, ?, ?, ?)",
                        (src, rel, dst, json.dumps(props, ensure_ascii=False)),
                    )
                    edge_inserted += 1

            ap = dpath / "attributes.json"
            if ap.exists():
                attrs = json.loads(ap.read_text(encoding="utf-8"))
                if isinstance(attrs, dict):
                    for ek, fields in attrs.items():
                        if isinstance(fields, dict):
                            for fname, fmeta in fields.items():
                                conn.execute(
                                    "INSERT OR REPLACE INTO attribute_defs(entity_type, name, meta) VALUES(?, ?, ?)",
                                    (ek.upper(), fname, json.dumps(fmeta, ensure_ascii=False)),
                                )

            tp = dpath / "entity_types.json"
            if tp.exists():
                etypes = json.loads(tp.read_text(encoding="utf-8"))
                if isinstance(etypes, dict):
                    for name, tmeta in etypes.items():
                        conn.execute(
                            "INSERT OR REPLACE INTO entity_types(name, label, file_name, prefix, meta, created_at) "
                            "VALUES(?, ?, ?, ?, ?, ?)",
                            (
                                name.upper(),
                                tmeta.get("label", name),
                                tmeta.get("file", f"{name.lower()}.json"),
                                tmeta.get("prefix", name.upper()),
                                json.dumps(tmeta, ensure_ascii=False),
                                now,
                            ),
                        )

            conn.execute(
                "INSERT INTO app_meta(key, value) VALUES('imported_from', ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                ("data/*.json bootstrap",),
            )
            conn.execute(
                "INSERT INTO app_meta(key, value) VALUES('imported_at', ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (now,),
            )

        ver = self._recompute_version()
        return dict(skipped=False, entities=inserted, edges=edge_inserted, data_version=ver)

    def _recompute_version(self) -> str:
        h = hashlib.sha256()
        with self.tx() as conn:
            for row in conn.execute("SELECT id, data FROM entities ORDER BY id").fetchall():
                h.update(row["id"].encode("utf-8"))
                h.update(row["data"].encode("utf-8"))
            for row in conn.execute("SELECT src, relation, dst FROM edges ORDER BY src, relation, dst").fetchall():
                h.update(f"{row['src']}|{row['relation']}|{row['dst']}".encode("utf-8"))
        ver = h.hexdigest()[:16]
        self.set_meta("data_version", ver)
        return ver

    # ------------------------------------------------------------------ entity CRUD
    def get_entity(self, eid: str) -> dict | None:
        with self.tx() as conn:
            row = conn.execute("SELECT id, entity_type, display, data FROM entities WHERE id=?", (eid,)).fetchone()
            if not row:
                return None
            rec = json.loads(row["data"])
            rec.setdefault("id", row["id"])
            return rec

    def list_entities(self, entity_type: str | None = None) -> list[dict]:
        with self.tx() as conn:
            if entity_type:
                rows = conn.execute(
                    "SELECT id, data FROM entities WHERE entity_type=? ORDER BY id", (entity_type.upper(),)
                ).fetchall()
            else:
                rows = conn.execute("SELECT id, data FROM entities ORDER BY entity_type, id").fetchall()
            out = []
            for r in rows:
                rec = json.loads(r["data"])
                rec.setdefault("id", r["id"])
                out.append(rec)
            return out

    def next_id(self, entity_type: str) -> str:
        etype = entity_type.upper()
        width = 3 if etype == "RAC" else 4
        prefix = etype
        with self.tx() as conn:
            rows = conn.execute("SELECT id FROM entities WHERE entity_type=?", (etype,)).fetchall()
        nums = []
        for r in rows:
            tail = r["id"][len(prefix):] if r["id"].startswith(prefix) else ""
            if tail.isdigit():
                nums.append(int(tail))
        nxt = max(nums, default=0) + 1
        return f"{prefix}{nxt:0{width}d}"

    def upsert_entity(self, entity_type: str, record: dict, eid: str | None = None) -> dict:
        etype = entity_type.upper()
        now = _now()
        rid = eid or record.get("id") or self.next_id(etype)
        rec = dict(record)
        rec["id"] = rid
        disp = _display_for(etype, rec)
        with self.tx() as conn:
            existing = conn.execute("SELECT created_at FROM entities WHERE id=?", (rid,)).fetchone()
            created = existing["created_at"] if existing else now
            conn.execute(
                "INSERT INTO entities(id, entity_type, display, data, created_at, updated_at) "
                "VALUES(?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET display=excluded.display, data=excluded.data, updated_at=excluded.updated_at",
                (rid, etype, disp, json.dumps(rec, ensure_ascii=False), created, now),
            )
        self._recompute_version()
        return rec

    def delete_entity(self, eid: str) -> bool:
        with self.tx() as conn:
            cur = conn.execute("DELETE FROM entities WHERE id=?", (eid,))
            conn.execute("DELETE FROM edges WHERE src=? OR dst=?", (eid, eid))
            deleted = cur.rowcount > 0
        if deleted:
            self._recompute_version()
        return deleted

    # ------------------------------------------------------------------ edge CRUD
    def list_edges(self, src: str | None = None, dst: str | None = None, relation: str | None = None) -> list[dict]:
        clauses, params = [], []
        if src:
            clauses.append("src=?"); params.append(src)
        if dst:
            clauses.append("dst=?"); params.append(dst)
        if relation:
            clauses.append("relation=?"); params.append(relation)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with self.tx() as conn:
            rows = conn.execute(f"SELECT src, relation, dst, props FROM edges {where} ORDER BY src, relation, dst", params).fetchall()
            out = []
            for r in rows:
                props = json.loads(r["props"] or "{}")
                e = {"source": r["src"], "target": r["dst"], "relation": r["relation"]}
                e.update(props)
                out.append(e)
            return out

    def add_edge(self, src: str, relation: str, dst: str, props: dict | None = None) -> None:
        with self.tx() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO edges(src, relation, dst, props) VALUES(?, ?, ?, ?)",
                (src, relation, dst, json.dumps(props or {}, ensure_ascii=False)),
            )
        self._recompute_version()

    def remove_edges(self, src: str | None = None, relation: str | None = None, dst: str | None = None) -> int:
        clauses, params = [], []
        if src:
            clauses.append("src=?"); params.append(src)
        if relation:
            clauses.append("relation=?"); params.append(relation)
        if dst:
            clauses.append("dst=?"); params.append(dst)
        if not clauses:
            return 0
        with self.tx() as conn:
            cur = conn.execute("DELETE FROM edges WHERE " + " AND ".join(clauses), params)
            n = cur.rowcount
        if n:
            self._recompute_version()
        return n

    # ------------------------------------------------------------------ dynamic attributes
    def list_attribute_defs(self) -> dict:
        out: dict[str, dict] = {}
        with self.tx() as conn:
            for r in conn.execute("SELECT entity_type, name, meta FROM attribute_defs ORDER BY entity_type, name").fetchall():
                out.setdefault(r["entity_type"].lower(), {})[r["name"]] = json.loads(r["meta"])
        return out

    def upsert_attribute_def(self, entity_type: str, name: str, meta: dict) -> None:
        with self.tx() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO attribute_defs(entity_type, name, meta) VALUES(?, ?, ?)",
                (entity_type.upper(), name, json.dumps(meta, ensure_ascii=False)),
            )

    def delete_attribute_def(self, entity_type: str, name: str) -> bool:
        with self.tx() as conn:
            cur = conn.execute("DELETE FROM attribute_defs WHERE entity_type=? AND name=?", (entity_type.upper(), name))
            return cur.rowcount > 0

    # ------------------------------------------------------------------ zones & floor
    def get_floor_config(self) -> dict | None:
        with self.tx() as conn:
            row = conn.execute("SELECT config FROM floor_config WHERE id=1").fetchone()
            return json.loads(row["config"]) if row else None

    def save_floor_config(self, cfg: dict) -> None:
        with self.tx() as conn:
            conn.execute(
                "INSERT INTO floor_config(id, config) VALUES(1, ?) "
                "ON CONFLICT(id) DO UPDATE SET config=excluded.config",
                (json.dumps(cfg, ensure_ascii=False),),
            )

    def list_zones(self) -> list[dict]:
        with self.tx() as conn:
            rows = conn.execute("SELECT id, name, data, created_at, updated_at FROM zones ORDER BY id").fetchall()
            out = []
            for r in rows:
                z = json.loads(r["data"])
                z["id"] = r["id"]
                z["name"] = r["name"]
                z["created_at"] = r["created_at"]
                z["updated_at"] = r["updated_at"]
                out.append(z)
            return out

    def get_zone(self, zid: str) -> dict | None:
        with self.tx() as conn:
            row = conn.execute("SELECT id, name, data, created_at, updated_at FROM zones WHERE id=?", (zid,)).fetchone()
            if not row:
                return None
            z = json.loads(row["data"])
            z["id"] = row["id"]
            z["name"] = row["name"]
            z["created_at"] = row["created_at"]
            z["updated_at"] = row["updated_at"]
            return z

    def save_zone(self, zid: str, name: str, data: dict) -> dict:
        now = _now()
        payload = {k: v for k, v in data.items() if k not in ("created_at", "updated_at")}
        payload["id"] = zid
        payload["name"] = name
        with self.tx() as conn:
            existing = conn.execute("SELECT created_at FROM zones WHERE id=?", (zid,)).fetchone()
            created = existing["created_at"] if existing else now
            conn.execute(
                "INSERT INTO zones(id, name, data, created_at, updated_at) VALUES(?, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET name=excluded.name, data=excluded.data, updated_at=excluded.updated_at",
                (zid, name, json.dumps(payload, ensure_ascii=False), created, now),
            )
        payload["created_at"] = created
        payload["updated_at"] = now
        return payload

    def delete_zone(self, zid: str) -> bool:
        with self.tx() as conn:
            # Never delete RACs — only detach their zone_id reference.
            conn.execute("UPDATE rack_layouts SET zone_id=NULL WHERE zone_id=?", (zid,))
            cur = conn.execute("DELETE FROM zones WHERE id=?", (zid,))
            return cur.rowcount > 0

    def next_zone_id(self) -> str:
        with self.tx() as conn:
            rows = conn.execute("SELECT id FROM zones").fetchall()
        nums = [int(r["id"][4:]) for r in rows if r["id"].startswith("ZONE") and r["id"][4:].isdigit()]
        return f"ZONE{max(nums, default=0) + 1:03d}"

    # ------------------------------------------------------------------ standalone partition walls
    def list_custom_walls(self) -> list[dict]:
        with self.tx() as conn:
            rows = conn.execute("SELECT id, data FROM custom_walls ORDER BY id").fetchall()
            out = []
            for r in rows:
                w = json.loads(r["data"])
                w["id"] = r["id"]
                out.append(w)
            return out

    def replace_custom_walls(self, walls: list[dict]) -> list[dict]:
        now = _now()
        clean = []
        with self.tx() as conn:
            conn.execute("DELETE FROM custom_walls")
            for idx, w in enumerate(walls, start=1):
                wid = str(w.get("id") or f"CW{idx:03d}")
                item = dict(
                    id=wid,
                    start=[round(float(w["start"][0]), 4), round(float(w["start"][1]), 4)],
                    end=[round(float(w["end"][0]), 4), round(float(w["end"][1]), 4)],
                    height=round(float(w.get("height", 0.9)), 3),
                    thickness=round(float(w.get("thickness", 0.08)), 3),
                    color=str(w.get("color", "#475569")),
                )
                conn.execute(
                    "INSERT INTO custom_walls(id, data, updated_at) VALUES(?, ?, ?)",
                    (wid, json.dumps(item, ensure_ascii=False), now),
                )
                clean.append(item)
        return clean

    # ------------------------------------------------------------------ rack layouts
    def get_rack_layouts(self) -> dict:
        with self.tx() as conn:
            rows = conn.execute("SELECT rac_id, x, z, rotation, placed, zone_id FROM rack_layouts").fetchall()
            return {
                r["rac_id"]: dict(
                    x=float(r["x"]), z=float(r["z"]), rotation=int(r["rotation"]),
                    placed=bool(r["placed"]), zone_id=r["zone_id"],
                )
                for r in rows
            }

    def save_rack_layout(self, rac_id: str, x: float, z: float, rotation: int, placed: bool, zone_id: str | None = None) -> None:
        now = _now()
        px = round(float(x), 4)
        pz = round(float(z), 4)
        rot = int(rotation) % 360
        pl = int(bool(placed))
        with self.tx() as conn:
            conn.execute(
                "INSERT INTO rack_layouts(rac_id, x, z, rotation, placed, zone_id) VALUES(?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(rac_id) DO UPDATE SET x=excluded.x, z=excluded.z, rotation=excluded.rotation, "
                "placed=excluded.placed, zone_id=COALESCE(excluded.zone_id, rack_layouts.zone_id)",
                (rac_id, round(px, 3), round(pz, 3), rot, pl, zone_id),
            )
            conn.execute(
                "INSERT INTO rac_placements("
                "  rac_id, zone_id, position_x, position_y, position_z, rotation_y, is_placed, created_at, updated_at"
                ") VALUES(?, ?, ?, 0.0, ?, ?, ?, ?, ?) "
                "ON CONFLICT(rac_id) DO UPDATE SET "
                "  zone_id=COALESCE(excluded.zone_id, rac_placements.zone_id), "
                "  position_x=excluded.position_x, "
                "  position_z=excluded.position_z, "
                "  rotation_y=excluded.rotation_y, "
                "  is_placed=excluded.is_placed, "
                "  updated_at=excluded.updated_at",
                (rac_id, zone_id, px, pz, float(rot), pl, now, now),
            )

    def set_rack_zone(self, rac_id: str, zone_id: str | None) -> None:
        now = _now()
        with self.tx() as conn:
            conn.execute(
                "INSERT INTO rack_layouts(rac_id, x, z, rotation, placed, zone_id) VALUES(?, 0, 0, 0, 0, ?) "
                "ON CONFLICT(rac_id) DO UPDATE SET zone_id=excluded.zone_id",
                (rac_id, zone_id),
            )
            conn.execute(
                "INSERT INTO rac_placements(rac_id, zone_id, created_at, updated_at) VALUES(?, ?, ?, ?) "
                "ON CONFLICT(rac_id) DO UPDATE SET zone_id=excluded.zone_id, updated_at=excluded.updated_at",
                (rac_id, zone_id, now, now),
            )

    # ------------------------------------------------------------------ permanent rac_placements API
    @staticmethod
    def _placement_row(r) -> dict:
        return dict(
            id=r["id"],
            rac_id=r["rac_id"],
            floor_id=r["floor_id"],
            zone_id=r["zone_id"],
            position_x=float(r["position_x"]),
            position_y=float(r["position_y"]),
            position_z=float(r["position_z"]),
            rotation_x=float(r["rotation_x"]),
            rotation_y=float(r["rotation_y"]),
            rotation_z=float(r["rotation_z"]),
            scale_x=float(r["scale_x"]),
            scale_y=float(r["scale_y"]),
            scale_z=float(r["scale_z"]),
            coordinate_system=r["coordinate_system"],
            is_placed=bool(r["is_placed"]),
            created_at=r["created_at"],
            updated_at=r["updated_at"],
        )

    def list_rac_placements(self) -> list[dict]:
        with self.tx() as conn:
            rows = conn.execute("SELECT * FROM rac_placements ORDER BY rac_id").fetchall()
            return [self._placement_row(r) for r in rows]

    def get_rac_placement(self, rac_id: str) -> dict | None:
        with self.tx() as conn:
            row = conn.execute("SELECT * FROM rac_placements WHERE rac_id=?", (rac_id,)).fetchone()
            return self._placement_row(row) if row else None

    def upsert_rac_placement(
        self,
        rac_id: str,
        *,
        floor_id: str = "FLOOR-1",
        zone_id: str | None = None,
        position_x: float = 0.0,
        position_y: float = 0.0,
        position_z: float = 0.0,
        rotation_x: float = 0.0,
        rotation_y: float = 0.0,
        rotation_z: float = 0.0,
        scale_x: float = 1.0,
        scale_y: float = 1.0,
        scale_z: float = 1.0,
        coordinate_system: str = "threejs-y-up-meters",
        is_placed: bool = True,
    ) -> dict:
        """Atomically persist full 3D placement in rac_placements and sync legacy rack_layouts."""
        now = _now()
        px = round(float(position_x), 4)
        py = round(float(position_y), 4)
        pz = round(float(position_z), 4)
        rx = round(float(rotation_x), 4)
        ry = round(float(rotation_y) % 360.0, 4)
        rz = round(float(rotation_z), 4)
        sx = round(float(scale_x), 4)
        sy = round(float(scale_y), 4)
        sz = round(float(scale_z), 4)
        placed_int = int(bool(is_placed))
        with self.tx() as conn:
            conn.execute(
                "INSERT INTO rac_placements("
                "  rac_id, floor_id, zone_id, position_x, position_y, position_z, "
                "  rotation_x, rotation_y, rotation_z, scale_x, scale_y, scale_z, "
                "  coordinate_system, is_placed, created_at, updated_at"
                ") VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(rac_id) DO UPDATE SET "
                "  floor_id=excluded.floor_id, "
                "  zone_id=excluded.zone_id, "
                "  position_x=excluded.position_x, "
                "  position_y=excluded.position_y, "
                "  position_z=excluded.position_z, "
                "  rotation_x=excluded.rotation_x, "
                "  rotation_y=excluded.rotation_y, "
                "  rotation_z=excluded.rotation_z, "
                "  scale_x=excluded.scale_x, "
                "  scale_y=excluded.scale_y, "
                "  scale_z=excluded.scale_z, "
                "  coordinate_system=excluded.coordinate_system, "
                "  is_placed=excluded.is_placed, "
                "  updated_at=excluded.updated_at",
                (rac_id, floor_id, zone_id, px, py, pz, rx, ry, rz, sx, sy, sz, coordinate_system, placed_int, now, now),
            )
            conn.execute(
                "INSERT INTO rack_layouts(rac_id, x, z, rotation, placed, zone_id) VALUES(?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(rac_id) DO UPDATE SET "
                "  x=excluded.x, z=excluded.z, rotation=excluded.rotation, "
                "  placed=excluded.placed, zone_id=excluded.zone_id",
                (rac_id, round(px, 3), round(pz, 3), int(round(ry)) % 360, placed_int, zone_id),
            )
            row = conn.execute("SELECT * FROM rac_placements WHERE rac_id=?", (rac_id,)).fetchone()
            return self._placement_row(row)

    # ------------------------------------------------------------------ audit
    def add_audit(self, source: str, action: str, summary: str, entity: dict | None = None, detail: dict | None = None) -> dict:
        ev = dict(
            id=uuid.uuid4().hex[:12],
            ts=_now(),
            source=source,
            action=action,
            summary=summary,
            entity_type=(entity or {}).get("type"),
            entity_id=(entity or {}).get("id"),
            detail=detail,
        )
        with self.tx() as conn:
            conn.execute(
                "INSERT INTO audit_events(id, ts, source, action, summary, entity_type, entity_id, detail) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                (ev["id"], ev["ts"], ev["source"], ev["action"], ev["summary"], ev["entity_type"], ev["entity_id"],
                 json.dumps(detail, ensure_ascii=False) if detail is not None else None),
            )
        return ev

    # ------------------------------------------------------------------ sync to data/*.json snapshot
    def sync_json(self, target_dir: str | Path | None = None) -> str:
        """Atomically write changed ``data/*.json`` snapshots from SQLite so the indexed graph reloads cleanly."""
        t0 = now_ms()
        out = Path(target_dir) if target_dir else self.data_dir
        if not out:
            return self.get_meta("data_version") or ""
        out.mkdir(parents=True, exist_ok=True)
        _json_log.info("JSON synchronization started -> %s", out.name)
        written = 0
        skipped = 0
        with self.tx() as conn:
            for etype, meta in config.ENTITY_FILES.items():
                rows = conn.execute(
                    "SELECT id, data FROM entities WHERE entity_type=? ORDER BY id", (etype,)
                ).fetchall()
                records = []
                for r in rows:
                    rec = json.loads(r["data"])
                    rec.setdefault("id", r["id"])
                    records.append(rec)
                if _atomic_write_json(out / meta["file"], records):
                    written += 1
                    _json_log.info("%s synchronized | records=%d", meta["file"], len(records))
                else:
                    skipped += 1

            edges = []
            for idx, r in enumerate(conn.execute("SELECT src, relation, dst, props FROM edges ORDER BY src, relation, dst").fetchall(), start=1):
                props = json.loads(r["props"] or "{}")
                e = {
                    "id": props.pop("id", None) or f"EDGE{idx:05d}",
                    "source": r["src"],
                    "target": r["dst"],
                    "relation": r["relation"],
                }
                e.update(props)
                edges.append(e)
            if _atomic_write_json(out / config.EDGE_FILE, edges):
                written += 1
                _json_log.info("%s synchronized | records=%d", config.EDGE_FILE, len(edges))
            else:
                skipped += 1

            attrs: dict[str, dict] = {}
            for r in conn.execute("SELECT entity_type, name, meta FROM attribute_defs ORDER BY entity_type, name").fetchall():
                attrs.setdefault(r["entity_type"].lower(), {})[r["name"]] = json.loads(r["meta"])
            if attrs:
                if _atomic_write_json(out / "attributes.json", attrs):
                    written += 1
                else:
                    skipped += 1

        ver = self._recompute_version()
        log_perf("JSON sync_json", now_ms() - t0, f"written={written} skipped={skipped}")
        return ver

    # ------------------------------------------------------------------ backup
    def backup(self, backup_dir: str | Path) -> dict:
        bdir = Path(backup_dir)
        bdir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest = bdir / f"iitm_db_{stamp}.sqlite3"
        with self.tx() as src:
            with sqlite3.connect(str(dest)) as dst:
                src.backup(dst)
        return dict(id=dest.name, path=str(dest), size_bytes=dest.stat().st_size, created_at=_now())


def _display_for(etype: str, rec: dict) -> str:
    keys = {
        "MACHINE": ("machine_number", "machine_name", "hostname"),
        "PERSON": ("name", "email"),
        "RAC": ("rac_name", "sheet"),
        "PDU": ("pdu_name", "name"),
        "SOCKET": ("socket_name", "name"),
        "UPS": ("ups_name", "name"),
        "MCB": ("mcb_name", "name"),
        "DB": ("db_name", "name"),
        "POWER": ("power_source", "name"),
    }.get(etype, ("name", "display"))
    for k in keys:
        v = rec.get(k)
        if v not in (None, ""):
            return str(v)
    return str(rec.get("id", ""))
