"""Excel workbook = the editable source of truth.  JSON files = generated data.

Every edit made through the application is applied to the *workbook* and the JSON
is regenerated with the project's own generator (generate_json_v2.py), so a
later manual regeneration from Excel can never lose an in-app change.

One edit is a transaction:

    lock -> check data version -> mutate workbook copy -> generate JSON into a temp dir
    -> apply the stable-ID registry -> diff against the live data -> (refuse silent
    removal of entities) -> back up workbook + JSON -> install atomically -> reload

Nothing is installed unless every step succeeds.
"""
from __future__ import annotations

import contextlib
import hashlib
import zipfile
import copy
import io
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

from . import config
from .idregistry import KINDS, REGISTRY_FILE, Registry, kinds_for, natural_keys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import generate_json_v2 as gen  # noqa: E402  (the project's original generator, unchanged)

GENERATED = [v[0] for v in KINDS.values()] + ["edges.json", "source_rows.json", "validation_report.json",
                                               "attributes.json", "entity_types.json"]
MAX_BACKUPS = 50


class EditError(Exception):
    """Raised for rejected edits.  ``status`` is the HTTP status the API should answer with."""

    def __init__(self, code, message, status=422, issues=None, **extra):
        super().__init__(message)
        self.code, self.status, self.issues, self.extra = code, status, issues or [], extra


# --------------------------------------------------------------------------- sheet wrapper
class Sheet:
    """Header-aware access to one worksheet.  Mirrors the generator's header handling."""

    def __init__(self, ws):
        self.ws = ws
        raw = [gen.clean(ws.cell(1, c).value) or f"UNNAMED_{c}" for c in range(1, ws.max_column + 1)]
        counts, self.headers = {}, []
        for h in raw:
            counts[h] = counts.get(h, 0) + 1
            self.headers.append(h if counts[h] == 1 else f"{h}_{counts[h]}")
        self._lookup = {gen.norm_header(h): i + 1 for i, h in enumerate(self.headers)}
        self._anchor = {}
        for rng in ws.merged_cells.ranges:
            for r in range(rng.min_row, rng.max_row + 1):
                for c in range(rng.min_col, rng.max_col + 1):
                    self._anchor[(r, c)] = (rng.min_row, rng.min_col)

    def col(self, *names):
        for n in names:
            c = self._lookup.get(gen.norm_header(n))
            if c:
                return c
        return None

    def value(self, r, c):
        """Cell value with merged ranges expanded (as the generator sees it)."""
        ar, ac = self._anchor.get((r, c), (r, c))
        return self.ws.cell(ar, ac).value

    def text(self, r, *names):
        c = self.col(*names)
        return gen.clean(self.value(r, c)) if c else ""

    def rows(self):
        return range(2, self.ws.max_row + 1)

    def machine_rows(self, number):
        c = self.col("MACHINE NUMBER")
        key = gen.clean(number).casefold()
        return [r for r in self.rows() if c and gen.clean(self.value(r, c)).casefold() == key and key]

    def person_rows(self, name, email):
        nk, ek = gen.clean(name).casefold(), gen.clean(email).casefold()
        out = []
        for r in self.rows():
            if self.text(r, "MACHINE NUMBER") and self.text(r, "NAME").casefold() == nk \
                    and self.text(r, "MAIL ID").casefold() == ek:
                out.append(r)
        return out

    def write(self, r, c, value):
        """Write to the real cell (the anchor of a merged range)."""
        ar, ac = self._anchor.get((r, c), (r, c))
        self.ws.cell(ar, ac).value = value
        return (ar, ac)


# --------------------------------------------------------------------------- service
def file_hash(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _has_formulas(path: Path) -> bool:
    try:
        with zipfile.ZipFile(path) as zf:
            return any(b"<f>" in zf.read(n) or b"<f " in zf.read(n)
                       for n in zf.namelist() if n.startswith("xl/worksheets/") and n.endswith(".xml"))
    except (zipfile.BadZipFile, OSError):
        return False


class WorkbookService:
    """The one place that reads and writes the central workbook.

    * every mutation is a transaction (``apply``) guarded by a thread lock + lock file,
    * the workbook *revision* is the SHA-1 of the file; writers pass the revision they started from
      (optimistic concurrency) and a changed file is refused with a conflict instead of overwritten,
    * the hash of every file the application itself installs is remembered (``known_hash``) so the
      watcher never mistakes the application's own writes for an external Excel edit.
    """

    def __init__(self, workbook_path, data_dir, storage_dir, store, bus=None, audit=None):
        self.workbook_path = Path(workbook_path)
        self.data_dir = Path(data_dir)
        self.storage_dir = Path(storage_dir)
        self.store = store
        self.bus, self.audit = bus, audit
        self._thread_lock = threading.RLock()
        self.backup_dir = self.storage_dir / "backups"
        self._rev_cache = (None, None)
        self.known_hash = None
        self.sync = dict(status="idle", last_sync=None, last_error=None, last_source=None, error_hash=None)
        self._state_path = self.storage_dir / "sync_state.json"
        self._formula_path = self.storage_dir / "formula_values.json"
        self._load_state()

    # ---- state ----------------------------------------------------------------------
    def _load_state(self):
        try:
            st = json.loads(self._state_path.read_text(encoding="utf-8"))
            self.known_hash = st.get("known_hash")
            self.sync.update(last_sync=st.get("last_sync"), last_source=st.get("last_source"))
        except (OSError, ValueError):
            self.known_hash = None

    def _save_state(self):
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        tmp = self._state_path.with_suffix(".tmp")
        gen.write_lf(tmp, json.dumps(dict(known_hash=self.known_hash, last_sync=self.sync["last_sync"],
                                          last_source=self.sync["last_source"]), indent=1))
        os.replace(tmp, self._state_path)

    def adopt_current(self):
        """First start: treat the workbook on disk as already reflected in the generated data."""
        if self.available and self.known_hash is None:
            self.known_hash = self.revision()
            self._save_state()

    # ---- discovery ------------------------------------------------------------------
    @property
    def available(self) -> bool:
        return self.workbook_path.exists()

    def revision(self) -> str | None:
        """Content revision of the workbook file (cached per mtime/size)."""
        try:
            st = self.workbook_path.stat()
        except OSError:
            return None
        sig = (st.st_mtime_ns, st.st_size)
        if self._rev_cache[0] != sig:
            self._rev_cache = (sig, file_hash(self.workbook_path)[:16])
        return self._rev_cache[1]

    def open_in_excel(self) -> bool:
        return (self.workbook_path.parent / ("~$" + self.workbook_path.name)).exists()

    def info(self) -> dict:
        st = self.workbook_path.stat() if self.available else None
        return dict(workbook=self.workbook_path.name, exists=self.available,
                    size_bytes=st.st_size if st else None,
                    modified=datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds") if st else None,
                    revision=self.revision(), open_in_excel=self.open_in_excel(),
                    sync=dict(self.sync, error_hash=None),
                    backups=self.list_backups(), generator="generate_json_v2.py")

    def list_backups(self):
        if not self.backup_dir.exists():
            return []
        out = []
        for d in sorted(self.backup_dir.iterdir(), reverse=True):
            if d.is_dir():
                out.append(dict(id=d.name, files=sorted(p.name for p in d.iterdir())[:3] + (["…"] if len(list(d.iterdir())) > 3 else [])))
        return out[:MAX_BACKUPS]

    # ---- locking --------------------------------------------------------------------
    @contextlib.contextmanager
    def transaction_lock(self, timeout=15.0):
        """Thread lock + cross-process lock file (portable)."""
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        lock_path = self.storage_dir / ".write.lock"
        with self._thread_lock:
            deadline = time.monotonic() + timeout
            fd = None
            while fd is None:
                try:
                    fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                    os.write(fd, str(os.getpid()).encode())
                except FileExistsError:
                    try:                                   # stale lock (crashed writer)
                        if time.time() - lock_path.stat().st_mtime > 60:
                            lock_path.unlink()
                            continue
                    except (FileNotFoundError, PermissionError):
                        continue
                    if time.monotonic() > deadline:
                        raise EditError("BUSY", "Another edit is in progress. Try again in a moment.", 423)
                    time.sleep(0.05)
            try:
                yield
            finally:
                os.close(fd)
                with contextlib.suppress(FileNotFoundError, PermissionError):
                    lock_path.unlink()

    # ---- formula values (the generator reads cached values) ---------------------------
    def formula_values(self) -> dict:
        try:
            return json.loads(self._formula_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def store_formula_values(self, values: dict):
        """values: {sheet: {"A1": computed value}} supplied by the browser spreadsheet engine."""
        cur = self.formula_values()
        for sheet, cells in values.items():
            cur.setdefault(sheet, {}).update(cells)
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        gen.write_lf(self._formula_path, json.dumps(cur))

    def _generation_source(self, staged: Path, tmp: Path) -> Path:
        """The generator reads cached values; a workbook re-saved by openpyxl has none for formulas.
        Build a values-only copy (cached value, else the value the browser engine computed)."""
        if not _has_formulas(staged):
            return staged
        from openpyxl import load_workbook
        sidecar = self.formula_values()
        wb = load_workbook(staged)
        cached = load_workbook(staged, data_only=True)
        for ws in wb.worksheets:
            for row in ws.iter_rows():
                for c in row:
                    if isinstance(c.value, str) and c.value.startswith("="):
                        v = cached[ws.title][c.coordinate].value
                        if v is None:
                            v = sidecar.get(ws.title, {}).get(c.coordinate)
                        c.value = v
        out = tmp / ("values-" + staged.name)
        wb.save(out)
        return out

    # ---- generation -----------------------------------------------------------------
    def _generate(self, xlsx: Path, out_dir: Path, registry: Registry, previous=None) -> tuple[dict, list]:
        with contextlib.redirect_stdout(io.StringIO()):
            gen.generate(xlsx, out_dir)
        outputs = {p.name: json.loads(p.read_text(encoding="utf-8")) for p in sorted(out_dir.glob("*.json"))}
        actions = registry.reconcile(outputs, previous)
        registry.apply(outputs)
        registry.update_racs(outputs, datetime.now().isoformat(timespec="seconds"))
        return outputs, actions

    @staticmethod
    def _ids(outputs):
        return {kind: {r["id"]: r for r in outputs.get(fn, [])} for kind, (fn, _) in kinds_for(outputs).items()}

    def _current_outputs(self):
        out = {}
        names = set(GENERATED) | {p.name for p in self.data_dir.glob("custom_*.json")}
        for f in names:
            p = self.data_dir / f
            if p.exists():
                out[f] = json.loads(p.read_text(encoding="utf-8"))
        return out

    # ---- the transaction ------------------------------------------------------------
    def apply(self, mutate, *, expected_version=None, expected_revision=None, confirm=False, rekeys=None,
              dry_run=False, write_workbook=True, source="api", action="workbook.edit", summary_text=None,
              entity=None, formula_values=None):
        """Run ``mutate(workbook)`` inside a transaction.  Returns a summary dict.

        ``mutate`` receives an openpyxl Workbook (formulas preserved) and raises EditError to reject;
        a dict it returns is exposed as ``summary["result"]``.
        ``rekeys`` is a callable(registry) applied to a *copy* of the registry before ID mapping.
        """
        if not self.available:
            raise EditError("NO_WORKBOOK", f"Workbook {self.workbook_path.name} not found; editing is unavailable.", 503)
        from openpyxl import load_workbook
        with self.transaction_lock():
            current = self.store.get()
            if expected_version and expected_version != current.version:
                raise EditError("STALE_DATA", "The data changed since you opened this record. Reload and try again.", 409,
                                current_version=current.version)
            rev0 = self.revision()
            if expected_revision and expected_revision != rev0:
                raise EditError("REVISION_CONFLICT",
                                "The workbook was changed by someone else (or by Excel) after you opened it. "
                                "Reload to see the latest version before saving.", 409,
                                current_revision=rev0, your_revision=expected_revision)
            with tempfile.TemporaryDirectory(prefix="iitm-edit-") as tmp:
                tmp = Path(tmp)
                staged = tmp / self.workbook_path.name
                result = None
                if write_workbook:
                    try:
                        wb = load_workbook(self.workbook_path)
                    except Exception as exc:                    # corrupted / unreadable workbook
                        raise EditError("WORKBOOK_UNREADABLE", f"The workbook cannot be read: {type(exc).__name__}. "
                                        "Restore a backup in Excel / data management.", 422)
                    result = mutate(wb)
                    wb.save(staged)
                else:                                           # regenerate only: never re-save the user's file
                    shutil.copy2(self.workbook_path, staged)
                    if not zipfile.is_zipfile(staged):
                        raise EditError("WORKBOOK_UNREADABLE", "The workbook file is not a valid .xlsx (it may be mid-save).", 422)
                if formula_values:
                    self.store_formula_values(formula_values)
                staged_hash = file_hash(staged)
                registry = Registry.load(self.data_dir)
                trial = copy.deepcopy(registry)
                if rekeys:
                    rekeys(trial)
                src = self._generation_source(staged, tmp)
                try:
                    outputs, recon = self._generate(src, tmp / "out", trial, natural_keys(self._current_outputs()))
                except EditError:
                    raise
                except Exception as exc:
                    raise EditError("WORKBOOK_INVALID", f"The workbook could not be processed: {type(exc).__name__}: {exc}", 422)
                report = outputs.get("validation_report.json", {})
                if report.get("edge_errors"):
                    raise EditError("INTEGRITY", "The change would create invalid relationships: "
                                    + "; ".join(report["edge_errors"][:3]), 422)
                before, after = self._ids(self._current_outputs()), self._ids(outputs)
                kinds = {**{k: None for k in before}, **{k: None for k in after}}
                removed = [dict(type=k, id=i, display=_disp(k, before[k][i]))
                           for k in kinds for i in before.get(k, {}) if i not in after.get(k, {})]
                added = [dict(type=k, id=i, display=_disp(k, after[k][i]))
                         for k in kinds for i in after.get(k, {}) if i not in before.get(k, {})]
                if removed and not confirm:
                    raise EditError(
                        "WOULD_REMOVE_ENTITIES",
                        "This change would remove " + ", ".join(f"{r['type']} {r['display']}" for r in removed[:5])
                        + " from the inventory (the workbook defines it only through machine rows). "
                          "Confirm to continue.", 409, removed=removed, added=added)
                summary = dict(removed=removed, added=added, dry_run=dry_run, reconciled=recon,
                               warnings=_integrity_warnings(outputs))
                if result is not None:
                    summary["result"] = result
                if dry_run:
                    return summary
                if write_workbook and self.revision() != rev0:      # someone replaced the file while we worked
                    raise EditError("REVISION_CONFLICT", "The workbook changed while saving. Reload and try again.", 409,
                                    current_revision=self.revision(), your_revision=rev0)
                backup_id = self._backup()
                self._install(staged, outputs, trial, write_workbook)
                self.known_hash = staged_hash[:16]
                self.sync.update(last_sync=datetime.now().isoformat(timespec="seconds"), last_source=source,
                                 status="idle", last_error=None)
                self._save_state()
                summary["backup_id"] = backup_id
            d = self.store.reload()
            summary["data_version"] = d.version
            summary["revision"] = self.revision()
            self._notify(source, action, summary_text, entity, summary)
            return summary

    def _notify(self, source, action, text, entity, summary):
        text = text or action
        if self.audit:
            for a in summary.get("reconciled", []):
                self.audit.add("system", "sync.reconcile", f"Identity preserved: {a['kind'].replace('_', ' ')}", detail=a)
            self.audit.add(source, action, text, entity, revision=summary["revision"], data_version=summary["data_version"],
                           added=[f"{a['type']} {a['display']}" for a in summary["added"]][:50],
                           removed=[f"{a['type']} {a['display']}" for a in summary["removed"]][:50])
        if self.bus:
            self.bus.publish("data_changed", source=source, action=action, summary=text, revision=summary["revision"],
                             data_version=summary["data_version"])

    # ---- external change (called by the watcher) -----------------------------------------
    def sync_external(self):
        """Reload the workbook that someone changed outside the application."""
        rev = self.revision()
        try:
            summary = self.apply(lambda wb: None, confirm=True, write_workbook=False, source="external-excel",
                                 action="workbook.external_change",
                                 summary_text="Workbook changed outside the application (Excel); data regenerated")
            return summary
        except EditError as exc:
            self.sync.update(status="error", last_error=str(exc), error_hash=self.revision(),
                             last_sync=datetime.now().isoformat(timespec="seconds"))
            if self.audit:
                self.audit.add("system", "sync.error", f"Synchronisation failed: {exc}", detail=dict(code=exc.code, revision=rev))
            if self.bus:
                self.bus.publish("sync_error", message=str(exc), code=exc.code)
            raise

    # ---- backup / install -----------------------------------------------------------
    def _backup(self) -> str:
        bid = datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]
        dest = self.backup_dir / bid
        (dest / "data").mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.workbook_path, dest / self.workbook_path.name)
        for f in list(self._current_outputs()) + [REGISTRY_FILE]:
            p = self.data_dir / f
            if p.exists():
                shutil.copy2(p, dest / "data" / f)
        old = sorted(d for d in self.backup_dir.iterdir() if d.is_dir())
        for d in old[:-MAX_BACKUPS]:
            shutil.rmtree(d, ignore_errors=True)
        return bid

    def _install(self, staged: Path, outputs: dict, registry: Registry, write_workbook=True):
        """Workbook first (the step that can fail on Windows when Excel holds the file), then the
        registry, then the generated JSON.  A failure leaves the previous consistent state."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp_files = []
        wb_tmp = self.workbook_path.with_suffix(".xlsx.tmp")
        try:
            for fname, data in outputs.items():
                t = self.data_dir / (fname + ".tmp")
                gen.write_lf(t, json.dumps(data, indent=2, ensure_ascii=False))
                tmp_files.append((t, self.data_dir / fname))
            with self.store.exclusive():                        # readers wait while files swap
                if write_workbook:
                    shutil.copy2(staged, wb_tmp)
                    try:
                        os.replace(wb_tmp, self.workbook_path)
                    except PermissionError:
                        raise EditError("WORKBOOK_LOCKED", "The workbook is locked (open in Excel?). Close it or try again; "
                                        "nothing was changed.", 423)
                registry.save()
                for t, final in tmp_files:
                    os.replace(t, final)
                for stale in self.data_dir.glob("custom_*.json"):   # custom entity types that no longer exist
                    if stale.name not in outputs:
                        stale.unlink()
        finally:
            for t, _ in tmp_files:
                with contextlib.suppress(FileNotFoundError):
                    t.unlink()
            with contextlib.suppress(FileNotFoundError, PermissionError):
                wb_tmp.unlink()

    def restore_backup(self, backup_id: str) -> dict:
        if not backup_id or "/" in backup_id or "\\" in backup_id or backup_id.startswith("."):
            raise EditError("BAD_BACKUP", "Invalid backup id.", 400)
        src = self.backup_dir / backup_id
        if not src.is_dir():
            raise EditError("NOT_FOUND", "No such backup.", 404)
        with self.transaction_lock():
            self._backup()                                      # the state we are leaving is itself backed up
            with self.store.exclusive():
                try:
                    shutil.copy2(src / self.workbook_path.name, self.workbook_path)
                except PermissionError:
                    raise EditError("WORKBOOK_LOCKED", "The workbook is locked (open in Excel?). Nothing was restored.", 423)
                for f in (src / "data").iterdir():
                    shutil.copy2(f, self.data_dir / f.name)
            self.known_hash = self.revision()
            self._save_state()
            d = self.store.reload()
            if self.audit:
                self.audit.add("api", "workbook.restore", f"Restored backup {backup_id}", detail=dict(backup=backup_id))
            if self.bus:
                self.bus.publish("data_changed", source="api", action="workbook.restore", summary=f"Restored backup {backup_id}",
                                 revision=self.revision(), data_version=d.version)
            return dict(data_version=d.version, restored=backup_id, revision=self.revision())

    def regenerate(self) -> dict:
        """Rebuild the JSON from the current workbook (e.g. after editing it in Excel)."""
        return self.apply(lambda wb: None, confirm=True, write_workbook=False, source="api", action="workbook.regenerate",
                          summary_text="Data regenerated from the workbook")


def _integrity_warnings(outputs: dict) -> list[str]:
    """Data-quality findings the user should see after a save (never blocking: a spreadsheet is edited stepwise)."""
    out = []
    rac_total = {r["id"]: (r.get("rac_name"), r.get("total_u")) for r in outputs.get("rac.json", [])}
    inst = {}
    for e in outputs.get("edges.json", []):
        if e["relation"] == "INSTALLED_IN":
            inst[e["source"]] = e["target"]
    taken = {}
    for m in outputs.get("machine.json", []):
        rid = inst.get(m["id"])
        nums = []
        for pos in m.get("positions", []):
            mm = re.match(r"^\s*P?\s*(\d+)\s*$", str(pos), re.I)
            if mm:
                nums.append(int(mm.group(1)))
        name, total = rac_total.get(rid, (None, None))
        for n in nums:
            if total and n > total:
                out.append(f"{m['machine_number']}: position P{n} is above the capacity of {name} ({total} U).")
            if (rid, n) in taken and taken[(rid, n)] != m["id"]:
                out.append(f"U{n} in {name} is used by more than one machine.")
            taken[(rid, n)] = m["id"]
    return out[:50]


def _disp(kind, rec):
    for f in ("name", "machine_number", "rac_name", "pdu_name", "socket_name", "ups_name", "mcb_name", "db_name"):
        if rec.get(f):
            return str(rec[f])
    for k, v in rec.items():
        if k.endswith("_name") and v:
            return str(v)
    return rec["id"]
