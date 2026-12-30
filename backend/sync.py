"""Detect changes made to the workbook outside the application (Microsoft Excel, a file copy, ...).

Loop prevention: ``WorkbookService.known_hash`` holds the revision of every file the application itself
installed; the watcher only reacts when the file's revision differs from it.
Partial-write safety: a change is processed only after the file has been *stable* (same mtime and size) for
``settle`` seconds and is a readable .xlsx.  While Excel holds the file the content may be read but not
replaced - the application's own writes then fail with WORKBOOK_LOCKED instead of overwriting Excel's work.
"""
from __future__ import annotations

import threading
import time
import zipfile

from .workbook import EditError, WorkbookService, file_hash


class SyncWatcher:
    def __init__(self, svc: WorkbookService, interval: float = 1.0, settle: float = 1.0):
        self.svc, self.interval, self.settle = svc, interval, settle
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_sig = None
        self._stable_since = None

    # ------------------------------------------------------------------
    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self.svc.adopt_current()
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="workbook-watcher", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _run(self):
        while not self._stop.wait(self.interval):
            try:
                self.check()
            except Exception:                       # noqa: BLE001 - the watcher must never die
                pass

    # ------------------------------------------------------------------
    def check(self) -> str:
        """One polling step.  Returns 'idle' | 'own' | 'waiting' | 'synced' | 'error' (used by tests)."""
        svc = self.svc
        if not svc.available:
            return "idle"
        try:
            st = svc.workbook_path.stat()
        except OSError:
            return "idle"
        sig = (st.st_mtime_ns, st.st_size)
        now = time.monotonic()
        if sig != self._last_sig:
            self._last_sig, self._stable_since = sig, now
        if self._stable_since is None or now - self._stable_since < self.settle:
            return "waiting" if svc.revision() != svc.known_hash else "idle"
        try:
            rev = svc.revision()
        except OSError:
            return "waiting"
        if rev == svc.known_hash:
            return "own"                            # our own write (or unchanged content): nothing to do
        if rev == svc.sync.get("error_hash"):
            return "error"                          # already failed for exactly this content; wait for a new save
        if not zipfile.is_zipfile(svc.workbook_path):
            svc.sync.update(status="error", last_error="The workbook file is not readable yet (being written?).")
            return "waiting"
        svc.sync["status"] = "syncing"
        if svc.bus:
            svc.bus.publish("sync_started", revision=rev)
        try:
            svc.sync_external()
            return "synced"
        except EditError:
            return "error"
