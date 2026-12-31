#!/usr/bin/env python3
"""Automated deployment compatibility checker for IITM Infrastructure Intelligence (DC-Infra).

Checks:
  1. Python version (>= 3.10; highlights Ubuntu 24.04 Python 3.12 compatibility).
  2. Required Python packages import cleanly.
  3. Environment configuration (.env presence without exposing secrets).
  4. Required directories exist and are writable.
  5. SQLite database accessibility & write permissions (read-only safe probe).
  6. JSON data files parse cleanly.
  7. Flask application initializes & exposes expected API routes.
  8. Frontend production build (frontend/dist/index.html & /assets) exists.
  9. Port configuration is valid.

Returns exit code 0 on PASS, 1 if any check fails.
"""
from __future__ import annotations

import importlib
import json
import os
import platform
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RESULTS: list[tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, ok, detail))
    status = "PASS" if ok else "FAIL"
    print(f"[{status}] {name}" + (f" — {detail}" if detail else ""))


def check_python() -> None:
    v = sys.version_info
    ok = (v.major, v.minor) >= (3, 10)
    record("Python version", ok, f"{platform.python_version()} on {platform.system()} {platform.machine()}")


def check_packages() -> None:
    required = ["flask", "werkzeug", "openpyxl", "reportlab", "numpy", "trimesh", "PIL"]
    optional = ["manifold3d", "gunicorn"]
    missing = []
    for mod in required:
        try:
            importlib.import_module(mod)
        except ImportError as exc:
            missing.append(f"{mod} ({exc})")
    record("Required Python packages", not missing, "all installed" if not missing else ", ".join(missing))

    opt_status = []
    for mod in optional:
        try:
            importlib.import_module(mod)
            opt_status.append(f"{mod}=ok")
        except ImportError:
            opt_status.append(f"{mod}=missing")
    print(f"[INFO] Optional packages — {', '.join(opt_status)}")


def check_env() -> None:
    env_file = ROOT / ".env"
    has_env = env_file.is_file()
    # Never print values of secrets!
    port_raw = os.environ.get("IITM_PORT", "5000")
    try:
        port = int(port_raw)
        port_ok = 1 <= port <= 65535
    except ValueError:
        port_ok = False
    record("Port configuration", port_ok, f"IITM_PORT={port_raw}")
    record(".env file / env config", True, "found .env" if has_env else "no .env file (using OS env / defaults)")


def check_dirs() -> None:
    data_dir = Path(os.environ.get("IITM_DATA_DIR") or ROOT / "data")
    storage_dir = Path(os.environ.get("IITM_STORAGE_DIR") or ROOT / "storage")
    for label, d in (("data dir", data_dir), ("storage dir", storage_dir)):
        try:
            d.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=str(d), prefix=".permcheck.", suffix=".tmp")
            os.close(fd)
            os.unlink(tmp)
            record(f"Directory writable: {label}", True, str(d))
        except OSError as exc:
            record(f"Directory writable: {label}", False, f"{d}: {exc}")


def check_db() -> None:
    storage_dir = Path(os.environ.get("IITM_STORAGE_DIR") or ROOT / "storage")
    db_file = Path(os.environ.get("IITM_DB_PATH") or storage_dir / "iitm.db")
    if not db_file.exists():
        record("SQLite database", True, f"{db_file} not created yet (will initialize on first run)")
        return
    try:
        conn = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True, timeout=10)
        try:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            entities_n = conn.execute("SELECT COUNT(*) FROM entities").fetchone()[0] if "entities" in tables else 0
            users_n = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] if "users" in tables else 0
        finally:
            conn.close()
        writable = os.access(db_file, os.W_OK)
        record("SQLite database readable & writable", writable, f"{db_file} | entities={entities_n} users={users_n}")
    except Exception as exc:
        record("SQLite database readable & writable", False, str(exc))


def check_json() -> None:
    data_dir = Path(os.environ.get("IITM_DATA_DIR") or ROOT / "data")
    json_files = sorted(data_dir.glob("*.json"))
    if not json_files:
        record("JSON data files", False, f"no *.json files found in {data_dir}")
        return
    bad = []
    for jf in json_files:
        try:
            json.loads(jf.read_text(encoding="utf-8"))
        except Exception as exc:
            bad.append(f"{jf.name}: {exc}")
    record("JSON data files valid UTF-8", not bad, f"{len(json_files)} file(s) valid" if not bad else "; ".join(bad))


def check_frontend() -> None:
    dist = ROOT / "frontend" / "dist"
    index = dist / "index.html"
    assets = dist / "assets"
    ok = index.is_file() and assets.is_dir() and any(assets.iterdir())
    js_count = len(list(assets.glob("*.js"))) if assets.is_dir() else 0
    css_count = len(list(assets.glob("*.css"))) if assets.is_dir() else 0
    record("Frontend production build", ok, f"index.html={'yes' if index.is_file() else 'no'} js={js_count} css={css_count}")


def check_flask() -> None:
    try:
        from backend.app import create_app
        app = create_app()
        rules = {r.rule for r in app.url_map.iter_rules()}
        needed = {"/api/health", "/api/auth/login", "/api/auth/me", "/api/twin/scene", "/api/workbook", "/api/schema"}
        missing = sorted(needed - rules)
        if missing:
            record("Flask app & API routes", False, f"missing routes: {missing}")
            return
        with app.test_client() as client:
            r = client.get("/api/health")
            ok = r.status_code == 200
            record("Flask app startup & /api/health", ok, f"HTTP {r.status_code} | routes={len(rules)}")
    except Exception as exc:
        record("Flask app startup & /api/health", False, f"{type(exc).__name__}: {exc}")


def main() -> int:
    print("IITM Infrastructure Intelligence — Deployment Check")
    print("===================================================")
    check_python()
    check_packages()
    check_env()
    check_dirs()
    check_db()
    check_json()
    check_frontend()
    check_flask()
    passed = sum(1 for _, ok, _ in RESULTS if ok)
    total = len(RESULTS)
    print(f"===================================================\nResult: {passed}/{total} checks passed.")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
