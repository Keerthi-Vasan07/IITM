"""Centralized backend logging configuration for IITM Infrastructure Intelligence.

Format:
    2026-12-31 10:15:22 | INFO | TWIN | [req-a1b2c3] RAC-01D moved to Zone B

Features:
    - Configurable log level via ``IITM_LOG_LEVEL`` env var (default: ``INFO``).
    - Configurable slow-operation threshold via ``IITM_SLOW_MS`` env var (default: ``500``).
    - Request-scoped correlation IDs using ``contextvars.ContextVar``.
    - Immediate console output (stdout) + rotating file handler (``storage/logs/backend.log``).
    - Idempotent setup: never attaches duplicate handlers or emits duplicate records.
    - Helper ``log_perf()`` logs duration and flags slow operations at WARNING level.
"""
from __future__ import annotations

import contextvars
import logging
import os
import sys
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("iitm_request_id", default="-")

_ROOT_NAME = "iitm"
_CONFIGURED = False
_CONFIG_LOCK = threading.Lock()
_DEFAULT_SLOW_MS = 500.0


def get_slow_ms() -> float:
    try:
        return max(10.0, float(os.environ.get("IITM_SLOW_MS", _DEFAULT_SLOW_MS)))
    except (TypeError, ValueError):
        return _DEFAULT_SLOW_MS


class _StructuredFormatter(logging.Formatter):
    """Readable timestamp | LEVEL | COMPONENT | [req-id] message formatter."""

    default_time_format = "%Y-%m-%d %H:%M:%S"
    default_msec_format = "%s.%03d"

    def format(self, record: logging.LogRecord) -> str:
        ts = self.formatTime(record, self.datefmt)
        component = getattr(record, "component", None)
        if not component:
            name = record.name
            if name.startswith(_ROOT_NAME + "."):
                component = name[len(_ROOT_NAME) + 1:].split(".")[0].upper()
            elif name == _ROOT_NAME:
                component = "APP"
            elif "werkzeug" in name:
                component = "HTTP"
            else:
                component = name.upper()
        req_id = getattr(record, "req_id", None) or request_id_var.get()
        prefix = f"[{req_id}] " if req_id and req_id != "-" else ""
        msg = record.getMessage()
        line = f"{ts} | {record.levelname} | {component} | {prefix}{msg}"
        if record.exc_info:
            line += "\n" + self.formatException(record.exc_info)
        return line


class _FlushingStreamHandler(logging.StreamHandler):
    def emit(self, record: logging.LogRecord) -> None:
        super().emit(record)
        try:
            self.flush()
        except Exception:  # noqa: BLE001
            pass


def setup_logging(log_dir: str | Path | None = None) -> logging.Logger:
    """Configure centralized logging once (safe to call repeatedly)."""
    global _CONFIGURED
    with _CONFIG_LOCK:
        level_name = os.environ.get("IITM_LOG_LEVEL", "INFO").upper().strip()
        level = getattr(logging, level_name, logging.INFO)
        root_logger = logging.getLogger(_ROOT_NAME)
        root_logger.setLevel(level)
        root_logger.propagate = False

        if not _CONFIGURED:
            fmt = _StructuredFormatter()
            console = _FlushingStreamHandler(sys.stdout)
            console.setLevel(level)
            console.setFormatter(fmt)
            root_logger.addHandler(console)

            # Optional rotating log file (keeps console logging primary).
            try:
                ldir = Path(log_dir) if log_dir else Path(__file__).resolve().parent.parent / "storage" / "logs"
                ldir.mkdir(parents=True, exist_ok=True)
                fh = RotatingFileHandler(
                    ldir / "backend.log",
                    maxBytes=5 * 1024 * 1024,
                    backupCount=3,
                    encoding="utf-8",
                )
                fh.setLevel(level)
                fh.setFormatter(fmt)
                root_logger.addHandler(fh)
            except Exception:  # noqa: BLE001 - never fail startup because of log file perms
                pass

            # Align werkzeug/flask loggers without duplicating output.
            wz = logging.getLogger("werkzeug")
            wz.setLevel(logging.WARNING)
            _CONFIGURED = True
        else:
            for h in root_logger.handlers:
                h.setLevel(level)

        return root_logger


def get_logger(component: str) -> logging.Logger:
    """Return a component-scoped logger (e.g. API, TWIN, DATABASE, JSON, WORKBOOK, QUERY, PERFORMANCE)."""
    comp = component.strip().upper()
    return logging.getLogger(f"{_ROOT_NAME}.{comp}")


def log_perf(operation: str, duration_ms: float, extra: str = "", threshold_ms: float | None = None) -> None:
    """Log execution timing; escalates to WARNING when exceeding the slow-operation threshold."""
    perf = get_logger("PERFORMANCE")
    limit = threshold_ms if threshold_ms is not None else get_slow_ms()
    suffix = f" | {extra}" if extra else ""
    if duration_ms >= limit:
        perf.warning("%s exceeded threshold (%.0fms) | %.1fms%s", operation, limit, duration_ms, suffix)
    else:
        perf.info("%s | %.1fms%s", operation, duration_ms, suffix)


def now_ms() -> float:
    return time.perf_counter() * 1000.0
