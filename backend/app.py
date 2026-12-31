"""Flask API + static frontend host.

All calculations happen server-side through backend.engine; the React frontend only
renders what this API returns.
"""
from __future__ import annotations

import hmac
import json
import mimetypes
import os
import re
import time
import uuid
from pathlib import Path

from flask import Flask, Response, g, jsonify, request, send_file, send_from_directory, stream_with_context
from werkzeug.exceptions import HTTPException

from . import access as access_mod
from . import bfs_search, config, db_ops, editing, explorer, guided, overview as overview_mod, schema as schema_mod, twin, zones as zones_mod
from . import export3d, metadata as metadata_mod, racs as racs_mod, reports, sheets as sheets_mod
from .audit import AuditLog
from .auth import CSRF_HEADER, SESSION_COOKIE, AuthService, cookie_secure_flag, load_dotenv_file
from .db import DEFAULT_DB_NAME, Database
from .events import EventBus
from .idregistry import Registry
from .importer import import_excel_to_db
from .logging_config import get_logger, log_perf, now_ms, request_id_var, setup_logging
from .sync import SyncWatcher
from .dataset import DatasetError
from .engine import execute, validate
from .presets import presets
from .quality import run_quality
from .spec import SpecError
from .storage import QueryStorage
from .store import DataStore
from .workbook import EditError, WorkbookService

ROOT = Path(__file__).resolve().parent.parent

# Ensure standard web asset MIME types even on systems whose OS registry overrides them
# (e.g. Windows mapping .js -> text/plain, which breaks ES module scripts under nosniff).
mimetypes.init()
_MIME_TYPES = {
    ".js": "application/javascript",
    ".mjs": "application/javascript",
    ".css": "text/css",
    ".json": "application/json",
    ".map": "application/json",
    ".svg": "image/svg+xml",
    ".wasm": "application/wasm",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".ttf": "font/ttf",
    ".ico": "image/x-icon",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".html": "text/html",
}
for _ext, _mime in _MIME_TYPES.items():
    mimetypes.add_type(_mime, _ext, strict=True)


def _send_asset(directory: Path, name: str):
    """Serve a file from directory with an explicit MIME type when known."""
    return send_from_directory(directory, name, mimetype=_MIME_TYPES.get(Path(name).suffix.lower()))


def create_app(data_dir=None, storage_dir=None, static_dir=None, workbook_path=None, watch=None, db_path=None) -> Flask:
    load_dotenv_file()
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024
    data_path = Path(data_dir or os.environ.get("IITM_DATA_DIR") or ROOT / "data")
    storage_path = Path(storage_dir or os.environ.get("IITM_STORAGE_DIR") or ROOT / "storage")
    store = DataStore(data_path)
    storage = QueryStorage(storage_path)
    layout = twin.LayoutStore(storage_path)
    db_file = Path(db_path or os.environ.get("IITM_DB_PATH") or storage_path / DEFAULT_DB_NAME)
    db = Database(db_file, data_dir=data_path)
    if not db.is_populated() and data_path.exists():
        db.bootstrap_from_json(data_path)
    auth = AuthService(db)
    auth.provision_admin_from_env()
    wb_path = Path(workbook_path or os.environ.get("IITM_WORKBOOK") or ROOT / "dataset_v1.xlsx")
    bus, audit = EventBus(), AuditLog(storage_path)
    workbook = WorkbookService(wb_path, data_path, storage_path, store, bus=bus, audit=audit)
    overrides = metadata_mod.Overrides(storage_path)
    editing.EXTRA_RULES = overrides
    watcher = SyncWatcher(workbook, interval=float(os.environ.get("IITM_WATCH_INTERVAL", "1.0")),
                          settle=float(os.environ.get("IITM_WATCH_SETTLE", "1.0")))
    if watch is None:
        watch = os.environ.get("IITM_WATCH", "0") == "1"
    static = Path(static_dir or ROOT / "frontend" / "dist").resolve()
    assets_dir = static / "assets"
    app.extensions.update(store=store, storage=storage, layout=layout, workbook=workbook, bus=bus, audit=audit,
                          watcher=watcher, overrides=overrides, db=db, auth=auth)
    if watch and workbook.available:
        watcher.start()
    elif workbook.available:
        workbook.adopt_current()

    def acc():
        return access_mod.from_headers(request.headers)

    def ds():
        return store.get()

    def _stamp_rac_zones_in_db(sync_workbook=False):
        """Stamp authoritative 3D zone, zone_id, and placed attributes onto all RAC entities in SQLite + JSON + store.

        When sync_workbook=True, updates the Excel workbook's ZONE column FIRST (since WorkbookService.apply
        regenerates data/*.json from Excel), then stamps the authoritative 3D zone attributes into SQLite,
        data/rac.json, and the in-memory store so JSON is never left without ZONE.
        """
        racks_db = db.get_rack_layouts()
        zones_by_id = {z["id"]: z for z in db.list_zones()}
        zone_by_sheet = {}
        # Build sheet -> authoritative zone name map first
        with db.tx() as conn:
            rows = conn.execute("SELECT id, data FROM entities WHERE entity_type='RAC'").fetchall()
            for r in rows:
                rid = r["id"]
                rec = json.loads(r["data"])
                rl = racks_db.get(rid) or {}
                zid = rl.get("zone_id")
                if not zid:
                    for z_rec in zones_by_id.values():
                        if rid in (z_rec.get("rac_ids") or []):
                            zid = z_rec["id"]
                            break
                z = zones_by_id.get(zid) if zid else None
                sh = rec.get("source_sheet") or rec.get("rac_name")
                if sh:
                    zone_by_sheet[sh] = z["name"] if z else None

        # Step 1: update Excel workbook first if requested (this regenerates JSON from Excel).
        wb_updated = False
        if sync_workbook and workbook.available and zone_by_sheet:
            wb_updated = racs_mod.sync_rac_zones_to_workbook(workbook, zone_by_sheet)
            if wb_updated and data_path.exists():
                db.bootstrap_from_json(data_path, force=True)

        # Step 2: stamp authoritative 3D zone, zone_id, and placed onto SQLite RAC entities.
        changed_db = False
        with db.tx() as conn:
            rows = conn.execute("SELECT id, data FROM entities WHERE entity_type='RAC'").fetchall()
            for r in rows:
                rid = r["id"]
                rec = json.loads(r["data"])
                rl = racks_db.get(rid) or {}
                zid = rl.get("zone_id")
                if not zid:
                    for z_rec in zones_by_id.values():
                        if rid in (z_rec.get("rac_ids") or []):
                            zid = z_rec["id"]
                            break
                z = zones_by_id.get(zid) if zid else None
                z_name = z["name"] if z else None
                z_id_val = z["id"] if z else None
                placed = bool(rl.get("placed", False))
                if rec.get("zone") != z_name or rec.get("zone_id") != z_id_val or rec.get("placed") != placed:
                    rec["zone"] = z_name
                    rec["zone_id"] = z_id_val
                    rec["placed"] = placed
                    conn.execute("UPDATE entities SET data=? WHERE id=?", (json.dumps(rec, ensure_ascii=False), rid))
                    changed_db = True

        # Step 3: write authoritative data/rac.json snapshot only when something actually changed.
        if changed_db or wb_updated:
            if data_path.exists():
                db.sync_json(data_path)
            store.reload()
        elif data_path.exists():
            # Guard against external/workbook regeneration overwriting rac.json without zone keys.
            try:
                rac_path = data_path / "rac.json"
                if rac_path.exists():
                    sample = json.loads(rac_path.read_text(encoding="utf-8"))
                    if sample and ("zone" not in sample[0] or "zone_id" not in sample[0] or "placed" not in sample[0]):
                        db.sync_json(data_path)
                        store.reload()
            except Exception:
                get_logger("APP").exception("Failed checking rac.json zone keys")
        return zone_by_sheet

    def _sync_db():
        """Keep SQLite synchronized after any WorkbookService mutation, preserving authoritative 3D RAC zones."""
        if data_path.exists():
            db.bootstrap_from_json(data_path, force=True)
            _stamp_rac_zones_in_db(sync_workbook=False)

    # Stamp authoritative ZONE attributes on startup so rac.json & Advanced Query start in sync.
    try:
        if data_path.exists():
            _stamp_rac_zones_in_db(sync_workbook=False)
    except Exception:
        pass

    # ---- editing authorisation: derived from authenticated user's role (ADMIN / EDITOR can edit, VIEWER read-only)
    def edit_state():
        read_only = os.environ.get("IITM_READ_ONLY") == "1"
        user = getattr(g, "user", None)
        can_role = bool(user and user.get("role") in ("ADMIN", "EDITOR"))
        ok = (not read_only) and can_role
        return dict(enabled=not read_only, requires_token=False, authorised=bool(ok),
                    read_only=read_only or (user is not None and not can_role),
                    role=user.get("role") if user else None,
                    workbook=workbook.available, db_engine="sqlite", db_path=str(db.path))

    def require_edit():
        user = getattr(g, "user", None)
        if not user:
            raise EditError("UNAUTHORIZED", "Authentication required.", 401)
        if user.get("role") not in ("ADMIN", "EDITOR"):
            raise EditError("FORBIDDEN", "Your account has read-only (VIEWER) permissions.", 403)
        st = edit_state()
        if not st["authorised"]:
            raise EditError("EDIT_FORBIDDEN", "Editing is disabled on this server.", 403)

    def require_admin():
        user = getattr(g, "user", None)
        if not user:
            raise EditError("UNAUTHORIZED", "Authentication required.", 401)
        if user.get("role") != "ADMIN":
            raise EditError("FORBIDDEN", "Administrator permissions are required.", 403)

    def err(code, message, status=400, **extra):
        return jsonify(dict(status="error", code=code, message=message, **extra)), status

    setup_logging()
    _app_log = get_logger("APP")
    _api_log = get_logger("API")
    _twin_log = get_logger("TWIN")
    _wb_log = get_logger("WORKBOOK")
    _query_log = get_logger("QUERY")

    _PUBLIC_API = {"/api/auth/login", "/api/auth/me", "/api/health"}
    _VIEWER_POST_OK = {
        "/api/query/validate", "/api/query/execute", "/api/guided/run",
        "/api/export", "/api/reports/query", "/api/reports/entity",
        "/api/auth/logout",
    }
    _auth_log = get_logger("AUTH")

    @app.before_request
    def _req_start():
        rid = request.headers.get("X-Request-ID") or f"req-{uuid.uuid4().hex[:8]}"
        g.request_id = rid
        g.req_t0 = now_ms()
        g._rid_token = request_id_var.set(rid)
        g.user = None
        g.csrf_token = None
        if not request.path.startswith("/api/"):
            return None
        if request.path != "/api/events":
            _api_log.info("%s %s started | ip=%s", request.method, request.path, request.remote_addr or "-")

        # Resolve session user (if cookie present).
        raw_tok = request.cookies.get(SESSION_COOKIE)
        user, csrf_tok = auth.get_session_user(raw_tok)
        g.user = user
        g.csrf_token = csrf_tok

        if request.path in _PUBLIC_API or request.method == "OPTIONS":
            return None

        # Require authentication on every protected API endpoint.
        if not user:
            _auth_log.warning("Unauthorized API access | %s %s | ip=%s", request.method, request.path, request.remote_addr or "-")
            return jsonify(dict(success=False, status="error", code="UNAUTHORIZED",
                                message="Authentication required.", error="Authentication required.",
                                request_id=rid)), 401

        # CSRF check on all state-changing requests authenticated via session cookie.
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            supplied_csrf = request.headers.get(CSRF_HEADER) or ""
            if not auth.verify_csrf(csrf_tok, supplied_csrf):
                _auth_log.warning("CSRF validation failed | user=%s | %s %s", user["username"], request.method, request.path)
                return jsonify(dict(success=False, status="error", code="CSRF_FAILED",
                                    message="Invalid or missing CSRF token.", error="Invalid or missing CSRF token.",
                                    request_id=rid)), 403

        # Admin-only endpoints.
        if request.path.startswith("/api/admin/"):
            if user["role"] != "ADMIN":
                _auth_log.warning("Forbidden admin access | user=%s | role=%s | %s %s",
                                  user["username"], user["role"], request.method, request.path)
                return jsonify(dict(success=False, status="error", code="FORBIDDEN",
                                    message="Administrator permissions required.", error="Administrator permissions required.",
                                    request_id=rid)), 403
            return None

        # Enforce read-only VIEWER role across mutating endpoints.
        if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.path not in _VIEWER_POST_OK:
            if user["role"] not in ("ADMIN", "EDITOR"):
                _auth_log.warning("Forbidden write attempt | user=%s | role=%s | %s %s",
                                  user["username"], user["role"], request.method, request.path)
                return jsonify(dict(success=False, status="error", code="FORBIDDEN",
                                    message="Your account has read-only (VIEWER) permissions.",
                                    error="Your account has read-only (VIEWER) permissions.",
                                    request_id=rid)), 403
        return None

    @app.after_request
    def headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        rid = getattr(g, "request_id", None)
        if rid:
            resp.headers["X-Request-ID"] = rid
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
            if request.path != "/api/events":
                dur = now_ms() - getattr(g, "req_t0", now_ms())
                lvl = _api_log.warning if resp.status_code >= 400 else _api_log.info
                lvl("%s %s completed | status=%d | duration=%.1fms", request.method, request.path, resp.status_code, dur)
                if resp.status_code < 500:
                    log_perf(f"{request.method} {request.path}", dur)
        tok = getattr(g, "_rid_token", None)
        if tok is not None:
            try:
                request_id_var.reset(tok)
            except ValueError:
                pass
        return resp

    @app.errorhandler(SpecError)
    def on_spec_error(e):
        return jsonify(dict(success=False, status="invalid", error="Invalid request", issues=e.issues,
                            request_id=getattr(g, "request_id", "-"))), 400

    @app.errorhandler(EditError)
    def on_edit_error(e):
        return jsonify(dict(success=False, status="error", code=e.code, message=str(e), error=str(e),
                            issues=e.issues, request_id=getattr(g, "request_id", "-"), **e.extra)), e.status

    @app.errorhandler(DatasetError)
    def on_dataset_error(e):
        _app_log.exception("Dataset error on %s %s", request.method, request.path)
        return jsonify(dict(success=False, status="error", code="DATASET_ERROR", message=str(e),
                            error="Dataset error", request_id=getattr(g, "request_id", "-"))), 500

    @app.errorhandler(HTTPException)
    def on_http_error(e):
        if request.path.startswith("/api/"):
            return jsonify(dict(success=False, status="error", code=e.name.upper().replace(" ", "_"),
                                message=e.description, error=e.description,
                                request_id=getattr(g, "request_id", "-"))), e.code
        return e

    @app.errorhandler(Exception)
    def on_unexpected_error(e):
        rid = getattr(g, "request_id", "-")
        _api_log.exception("Unhandled exception on %s %s", request.method, request.path)
        return jsonify(dict(success=False, status="error", code="INTERNAL_ERROR",
                            error="Internal server error", message="Internal server error",
                            request_id=rid)), 500

    @app.errorhandler(413)
    def too_big(_):
        return err("REQUEST_TOO_LARGE", "Request body exceeds 1 MB.", 413)

    @app.errorhandler(404)
    def not_found(_):
        if request.path.startswith("/api/"):
            return err("NOT_FOUND", "Unknown API endpoint.", 404)
        return Response("Not found", 404, mimetype="text/plain")

    def body():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise SpecError([dict(code="INVALID_JSON", path="", message="Body must be a JSON object.")])
        return data

    # ------------------------------------------------------------------ auth & admin user management
    @app.get("/api/auth/me")
    def auth_me():
        if not g.user:
            return jsonify(authenticated=False, user=None, csrf_token=None, needs_setup=not auth.has_admin())
        return jsonify(authenticated=True, user=g.user, csrf_token=g.csrf_token, needs_setup=False)

    @app.post("/api/auth/login")
    def auth_login():
        data = body()
        username = str(data.get("username") or "")
        password = str(data.get("password") or "")
        user, err_msg, code = auth.authenticate(username, password, request.remote_addr or "-")
        if not user:
            return jsonify(dict(success=False, status="error", code="LOGIN_FAILED",
                                message=err_msg, error=err_msg, request_id=getattr(g, "request_id", "-"))), code
        raw_tok, csrf_tok, expires = auth.create_session(user["id"])
        resp = jsonify(authenticated=True, user=user, csrf_token=csrf_tok)
        resp.set_cookie(
            SESSION_COOKIE,
            raw_tok,
            httponly=True,
            samesite="Lax",
            secure=cookie_secure_flag(request.is_secure),
            expires=expires,
            path="/",
        )
        return resp

    @app.post("/api/auth/logout")
    def auth_logout():
        raw_tok = request.cookies.get(SESSION_COOKIE)
        user = getattr(g, "user", None)
        auth.destroy_session(raw_tok)
        if user:
            _auth_log.info("Logout | user_id=%s | username=%s", user["id"], user["username"])
        resp = jsonify(authenticated=False, status="logged_out")
        resp.delete_cookie(SESSION_COOKIE, path="/")
        return resp

    @app.get("/api/admin/users")
    def admin_users_list():
        require_admin()
        return jsonify(users=auth.list_users())

    @app.post("/api/admin/users")
    def admin_users_create():
        require_admin()
        data = body()
        username = str(data.get("username") or "")
        password = str(data.get("password") or "")
        confirm = data.get("confirm_password")
        role = str(data.get("role") or "VIEWER").strip().upper()
        if confirm is not None and str(confirm) != password:
            return err("PASSWORD_MISMATCH", "Passwords do not match.", 422)
        if role not in ("VIEWER", "EDITOR"):
            return err("INVALID_ROLE", "New user permission must be VIEWER or EDITOR.", 422)
        try:
            user = auth.create_user(username, password, role=role, actor=g.user["username"])
        except ValueError as exc:
            msg = str(exc)
            return err("DUPLICATE_USER" if "already exists" in msg.lower() else "INVALID_USER", msg,
                       409 if "already exists" in msg.lower() else 422)
        audit.add("admin", "user.create", f"Created {role} user '{user['username']}'",
                  dict(type="USER", id=user["id"], display=user["username"]))
        return jsonify(status="created", user=user), 201

    @app.put("/api/admin/users/<user_id>")
    def admin_users_update(user_id):
        require_admin()
        data = body()
        role = data.get("role")
        is_active = data.get("is_active")
        target = auth.get_user(user_id)
        if not target:
            return err("NOT_FOUND", f"User '{user_id}' not found.", 404)
        # Prevent promoting non-admin to ADMIN via API or changing admin role improperly.
        if role is not None and str(role).strip().upper() == "ADMIN" and target["role"] != "ADMIN":
            return err("INVALID_ROLE", "Cannot assign ADMIN permission through user management.", 422)
        try:
            updated = auth.update_user(user_id, role=role, is_active=is_active, actor=g.user["username"])
        except ValueError as exc:
            return err("INVALID_USER_UPDATE", str(exc), 422)
        audit.add("admin", "user.update", f"Updated user '{updated['username']}' (role={updated['role']}, active={updated['is_active']})",
                  dict(type="USER", id=user_id, display=updated["username"]))
        return jsonify(status="updated", user=updated)

    @app.post("/api/admin/users/<user_id>/reset-password")
    def admin_users_reset_password(user_id):
        require_admin()
        data = body()
        password = str(data.get("password") or "")
        confirm = data.get("confirm_password")
        if confirm is not None and str(confirm) != password:
            return err("PASSWORD_MISMATCH", "Passwords do not match.", 422)
        try:
            updated = auth.reset_password(user_id, password, actor=g.user["username"])
        except KeyError as exc:
            return err("NOT_FOUND", str(exc), 404)
        except ValueError as exc:
            return err("INVALID_PASSWORD", str(exc), 422)
        audit.add("admin", "user.reset_password", f"Reset password for user '{updated['username']}'",
                  dict(type="USER", id=user_id, display=updated["username"]))
        return jsonify(status="updated", user=updated)

    @app.delete("/api/admin/users/<user_id>")
    def admin_users_delete(user_id):
        require_admin()
        try:
            removed = auth.delete_user(user_id, actor=g.user["username"])
        except KeyError as exc:
            return err("NOT_FOUND", str(exc), 404)
        except ValueError as exc:
            return err("INVALID_USER_DELETE", str(exc), 422)
        audit.add("admin", "user.delete", f"Deleted user '{removed['username']}'",
                  dict(type="USER", id=user_id, display=removed["username"]))
        return jsonify(status="deleted", id=user_id)

    # ------------------------------------------------------------------ meta
    @app.get("/api/health")
    def health():
        if not getattr(g, "user", None):
            return jsonify(status="ok", authenticated=False, auth_required=True, needs_setup=not auth.has_admin())
        d = ds()
        return jsonify(status="ok", authenticated=True, data_version=d.version, contacts_visible=True, editing=edit_state(),
                       graph_loads=store.loads, counts={t: len(i) for t, i in d.ids_by_type.items()},
                       missing_files=d.missing_files)

    @app.get("/api/schema")
    def schema():
        return jsonify(schema_mod.build_schema(ds()))

    @app.get("/api/schema/values")
    def schema_values():
        etype, fname = request.args.get("entity", ""), request.args.get("field", "")
        d = ds()
        info = schema_mod.field_info(d, etype, fname)
        if info is None:
            return err("FIELD_NOT_FOUND", f"No field {etype}.{fname}.", 404)
        return jsonify(schema_mod.field_values(d, etype, fname, int(request.args.get("limit", 200))))

    @app.get("/api/schema/paths")
    def schema_paths():
        src, dst = request.args.get("from", ""), request.args.get("to", "")
        if src not in config.ENTITY_FILES or dst not in config.ENTITY_FILES:
            return err("UNKNOWN_ENTITY", "from/to must be entity types.")
        paths = schema_mod.type_paths(ds(), src, dst)
        return jsonify(from_=src, to=dst, ambiguous=len(paths) > 1, paths=paths)

    # ----------------------------------------------------------------- query
    @app.post("/api/query/validate")
    def q_validate():
        data = body()
        return jsonify(validate(ds(), data.get("spec", data), acc()))

    @app.post("/api/query/execute")
    def q_execute():
        data = body()
        spec = data.get("spec")
        if spec is None:
            raise SpecError([dict(code="MISSING_SPEC", path="/spec", message="Body needs a 'spec' object.")])
        page = data.get("page") or {}
        support = bool(data.get("include_supporting", True))
        d, a = ds(), acc()
        key = (d.version, a.contacts, store.spec_hash(spec), page.get("offset", 0), page.get("size"), support)
        result, hit = store.cached(key, lambda: execute(d, spec, a, page, support))
        result = dict(result, meta=dict(result.get("meta", {}), cache_hit=hit))
        if data.get("record", True):
            storage.add_history(result.get("spec", spec), result["status"],
                                result.get("page", {}).get("total_rows"), result.get("meta", {}).get("elapsed_ms"),
                                store.spec_hash(result.get("spec", spec)))
        if data.get("saved_id"):
            storage.touch_saved(str(data["saved_id"]))
        return jsonify(result)

    @app.get("/api/resolve")
    def resolve_ep():
        from .resolve import resolve
        types = [request.args["entity"]] if request.args.get("entity") else None
        return jsonify(resolve(ds(), request.args.get("q", ""), acc(), types))

    @app.get("/api/presets")
    def presets_ep():
        return jsonify(presets())

    # -------------------------------------------------------------- explorer
    @app.get("/api/search")
    def search():
        return jsonify(explorer.search(ds(), request.args.get("q", ""), acc()))

    @app.get("/api/search/graph")
    def search_graph():
        q = request.args.get("q", "")
        start_id = request.args.get("start_id") or None
        raw_depth = request.args.get("depth", "2")
        max_depth = None if raw_depth.lower() in ("all", "unlimited", "none") else max(0, min(int(raw_depth), 12))
        types = {t.upper() for t in request.args.get("types", "").split(",") if t.strip()} or None
        rels = {r.upper() for r in request.args.get("relations", "").split(",") if r.strip()} or None
        return jsonify(bfs_search.search_with_bfs(ds(), q, start_id=start_id, max_depth=max_depth,
                                                  entity_types=types, relations=rels))

    @app.get("/api/index/stats")
    def index_stats():
        d = ds()
        return jsonify(d.attr_index.stats() | dict(data_version=d.version, edges=len(d.edges)))

    @app.get("/api/entity/<eid>")
    def entity(eid):
        r = explorer.entity_detail(ds(), eid, acc())
        return jsonify(r) if r else err("NOT_FOUND", f"No entity '{eid}'.", 404)

    @app.get("/api/entity/<eid>/tree")
    def entity_tree(eid):
        d = ds()
        if not d.has(eid):
            return err("NOT_FOUND", f"No entity '{eid}'.", 404)
        direction = request.args.get("direction", "forward")
        if direction not in ("forward", "reverse", "both"):
            return err("INVALID_DIRECTION", "direction must be forward, reverse or both.")
        rels = [r for r in request.args.get("relations", "").split(",") if r] or None
        return jsonify(explorer.tree(d, eid, direction, int(request.args.get("depth", 2)), rels))

    @app.get("/api/entity/<eid>/paths")
    def entity_paths(eid):
        d = ds()
        if not d.has(eid):
            return err("NOT_FOUND", f"No entity '{eid}'.", 404)
        direction = request.args.get("direction", "upstream")
        if direction not in ("upstream", "downstream"):
            return err("INVALID_DIRECTION", "direction must be upstream or downstream.")
        return jsonify(explorer.connectivity_paths(d, eid, direction))

    # ---------------------------------------------- dashboards, DQ, analytics
    @app.get("/api/overview")
    def overview():
        d, a = ds(), acc()
        r, _ = store.cached(("overview", d.version, a.contacts), lambda: overview_mod.overview(d, a))
        return jsonify(r)

    @app.get("/api/analytics")
    def analytics():
        d, a = ds(), acc()
        r, _ = store.cached(("analytics", d.version, a.contacts), lambda: overview_mod.analytics(d, a))
        return jsonify(r)

    @app.get("/api/quality")
    def quality():
        d = ds()
        r, _ = store.cached(("quality", d.version), lambda: run_quality(d))
        return jsonify(r)


    # ------------------------------------------------------------ 3D digital twin
    def _sync_rac_zone_for_position(rid, x, z, placed, zones_list=None):
        """Synchronize one RAC's zone_id and zones.rac_ids from its 3D floor position.

        Returns a dict describing the resulting association (including ambiguous matches if any).
        """
        zones_list = zones_list if zones_list is not None else db.list_zones()
        racks_db = db.get_rack_layouts()
        prev_zid = (racks_db.get(rid) or {}).get("zone_id")
        if placed:
            matched, all_matches = zones_mod.detect_containing_zone(x, z, zones_list)
            new_zid = matched["id"] if matched else None
            ambiguous = [m["id"] for m in all_matches] if len(all_matches) > 1 else []
        else:
            matched, new_zid, ambiguous = None, None, []

        db.set_rack_zone(rid, new_zid)

        changed_zones = []
        for z_rec in zones_list:
            zid = z_rec["id"]
            cur_ids = list(z_rec.get("rac_ids") or [])
            should_have = (new_zid == zid)
            has_it = rid in cur_ids
            if should_have and not has_it:
                cur_ids.append(rid)
                z_rec["rac_ids"] = cur_ids
                db.save_zone(zid, z_rec["name"], z_rec)
                changed_zones.append(zid)
            elif not should_have and has_it:
                cur_ids = [r for r in cur_ids if r != rid]
                z_rec["rac_ids"] = cur_ids
                db.save_zone(zid, z_rec["name"], z_rec)
                changed_zones.append(zid)

        return dict(
            rac_id=rid,
            prev_zone_id=prev_zid,
            zone_id=new_zid,
            zone_name=matched["name"] if matched else None,
            zone_color=matched.get("fill_color") if matched else None,
            ambiguous_zones=ambiguous,
            changed=(prev_zid != new_zid) or bool(changed_zones),
        )

    def _sync_all_placed_rac_zones():
        """Re-evaluate zone association for every currently placed RAC."""
        zones_list = db.list_zones()
        racks_db = db.get_rack_layouts()
        results = []
        for rid, rl in racks_db.items():
            if rl.get("placed"):
                results.append(_sync_rac_zone_for_position(rid, rl["x"], rl["z"], True, zones_list=zones_list))
        return results

    @app.get("/api/twin/scene")
    def twin_scene():
        d = ds()
        sc, _ = store.cached(("scene", d.version, layout.path.stat().st_mtime_ns if layout.path.exists() else 0),
                             lambda: twin.build_scene(d, layout))
        zp = zones_mod.build_zones_payload(db)
        placements_db = {p["rac_id"]: p for p in db.list_rac_placements()}
        racks_db = db.get_rack_layouts()
        zones_by_id = {z["id"]: z for z in zp["zones"]}
        out = dict(sc)
        enriched_racks = []
        for r in sc.get("racks") or []:
            rid = r.get("id")
            pm = placements_db.get(rid)
            rl = racks_db.get(rid) or {}
            zid = pm["zone_id"] if pm else rl.get("zone_id")
            z = zones_by_id.get(zid) if zid else None
            rc = dict(r)
            base_layout = dict(r.get("layout") or {})
            if pm:
                base_layout.update(
                    x=pm["position_x"],
                    z=pm["position_z"],
                    rotation=int(round(pm["rotation_y"])) % 360,
                    placed=bool(pm["is_placed"]),
                    position_x=pm["position_x"],
                    position_y=pm["position_y"],
                    position_z=pm["position_z"],
                    rotation_x=pm["rotation_x"],
                    rotation_y=pm["rotation_y"],
                    rotation_z=pm["rotation_z"],
                    scale_x=pm["scale_x"],
                    scale_y=pm["scale_y"],
                    scale_z=pm["scale_z"],
                    floor_id=pm["floor_id"],
                    coordinate_system=pm["coordinate_system"],
                    zone_id=zid,
                    source="database",
                )
            else:
                base_layout["zone_id"] = zid
            rc["layout"] = base_layout
            rc["zone_id"] = z["id"] if z else None
            rc["zone_name"] = z["name"] if z else None
            rc["zone_color"] = z.get("fill_color") if z else None
            enriched_racks.append(rc)
        out["racks"] = enriched_racks
        out["unplaced"] = [
            dict(
                id=r["id"],
                name=r["name"],
                total_u=r["total_u"],
                machine_count=len(r.get("machine_ids") or []),
                used_u=r.get("used_u", 0),
                zone_id=r.get("zone_id"),
                zone_name=r.get("zone_name"),
                zone_color=r.get("zone_color"),
                provisional_zone=bool(r.get("zone_id")),
            )
            for r in enriched_racks
            if not r["layout"].get("placed")
        ]
        out["zones"] = zp["zones"]
        out["walls"] = zp["walls"]
        out["default_tile_ft"] = zp["default_tile_ft"]
        fl = db.get_floor_config() or layout.floor()
        out["floor"] = fl
        out["room"] = dict(out.get("room", {}), **fl, w=fl["width"], d=fl["length"], grid=fl.get("grid_spacing", twin.GRID))
        return jsonify(out)

    @app.get("/api/entities")
    def entities_list():
        """Light list of one entity type (id, display, disambiguating subtitle) for pickers."""
        etype = request.args.get("type", "")
        if etype not in config.ENTITY_FILES:
            return err("UNKNOWN_ENTITY", "type must be an entity type.")
        d = ds()
        counts: dict = {}
        if etype == "PERSON":
            from .util import alnum_key
            for p in d.ids_by_type["PERSON"]:
                k = alnum_key(d.display(p))
                counts[k] = counts.get(k, 0) + 1
        out = []
        for eid in d.ids_by_type[etype]:
            r = twin._result(d, eid, etype, 0, "id", eid, counts)
            out.append(dict(id=eid, display=r["display"], subtitle=r["subtitle"], duplicate_name=r["duplicate_name"]))
        return jsonify(out)

    @app.get("/api/twin/mapping")
    def twin_mapping():
        d = ds()
        return jsonify(twin.build_scene(d, layout)["mapping"])

    @app.get("/api/twin/layout")
    def twin_layout_get():
        d = ds()
        fl = db.get_floor_config() or layout.floor()
        return jsonify(dict(room=dict(w=fl["width"], d=fl["length"], grid=fl["grid_spacing"]), floor=fl, racks=layout.get(d.ids_by_type["RAC"])))

    @app.put("/api/twin/layout")
    def twin_layout_put():
        require_edit()
        data = body()
        racks = data.get("racks")
        if not isinstance(racks, dict):
            raise SpecError([dict(code="INVALID_LAYOUT", path="/racks", message="racks must be an object of RAC id -> position.")])
        authoritative_floor = db.get_floor_config() or layout.floor()
        res = layout.save(
            racks,
            set(ds().ids_by_type["RAC"]),
            auto_snap=bool(data.get("auto_snap", True)),
            floor_override=authoritative_floor,
        )
        if not res["ok"]:
            return err("INVALID_LAYOUT", "; ".join(res["problems"]), 422, problems=res["problems"])
        saved_racks = res.get("racks", racks)
        d = ds()
        zones_list = db.list_zones()
        zone_updates = {}
        warnings = []
        for rid, p in saved_racks.items():
            px, pz = float(p.get("x", 0)), float(p.get("z", 0))
            prot = int(p.get("rotation", 0))
            placed = bool(p.get("placed", True))
            db.save_rack_layout(rid, px, pz, prot, placed)
            z_info = _sync_rac_zone_for_position(rid, px, pz, placed, zones_list=zones_list)
            zone_updates[rid] = z_info
            if z_info["ambiguous_zones"]:
                warnings.append(f"RAC {d.display(rid)} overlaps multiple zones ({', '.join(z_info['ambiguous_zones'])}); left unassigned.")
                _twin_log.warning("RAC %s overlaps multiple zones (%s); left unassigned", d.display(rid), ", ".join(z_info["ambiguous_zones"]))
            elif placed:
                _twin_log.info("RAC %s placed at x=%.2f, z=%.2f, rot=%d° | zone=%s (prev=%s)",
                               d.display(rid), px, pz, prot, z_info["zone_name"] or "Unassigned", z_info["prev_zone_id"] or "none")
            else:
                _twin_log.info("RAC %s removed from 3D floor -> Unplaced RACs (prev_zone=%s)",
                               d.display(rid), z_info["prev_zone_id"] or "none")
            zone_note = (f" → zone '{z_info['zone_name']}'" if z_info["zone_name"]
                         else " → unassigned (outside zones)" if placed and z_info["prev_zone_id"] else "")
            audit.add("digital-twin", "layout.place" if placed else "layout.unplace",
                      f"RAC {d.display(rid)} " + (f"placed at x={px:.2f}, z={pz:.2f}, rotation {prot}°{zone_note}"
                                                  if placed else "removed from the floor"),
                      dict(type="RAC", id=rid, display=d.display(rid)))
        _stamp_rac_zones_in_db(sync_workbook=True)
        bus.publish("layout_changed", racks=list(saved_racks), zone_updates={
            rid: dict(zone_id=u["zone_id"], zone_name=u["zone_name"], zone_color=u["zone_color"])
            for rid, u in zone_updates.items()
        })
        return jsonify(status="saved", racks=layout.get(d.ids_by_type["RAC"]), zone_updates=zone_updates, warnings=warnings)

    # ------------------------------------------------------------ permanent rac_placements API
    def _parse_placement_payload(data: dict) -> dict:
        px = data.get("position_x", data.get("x", 0.0))
        py = data.get("position_y", data.get("y", 0.0))
        pz = data.get("position_z", data.get("z", 0.0))
        rx = data.get("rotation_x", 0.0)
        ry = data.get("rotation_y", data.get("rotation", 0.0))
        rz = data.get("rotation_z", 0.0)
        sx = data.get("scale_x", 1.0)
        sy = data.get("scale_y", 1.0)
        sz = data.get("scale_z", 1.0)
        is_placed = bool(data.get("is_placed", data.get("placed", True)))
        floor_id = str(data.get("floor_id") or "FLOOR-1").strip() or "FLOOR-1"
        coord_sys = str(data.get("coordinate_system") or "threejs-y-up-meters").strip() or "threejs-y-up-meters"
        return dict(
            floor_id=floor_id,
            coordinate_system=coord_sys,
            position_x=float(px),
            position_y=float(py),
            position_z=float(pz),
            rotation_x=float(rx),
            rotation_y=float(ry) % 360.0,
            rotation_z=float(rz),
            scale_x=float(sx),
            scale_y=float(sy),
            scale_z=float(sz),
            is_placed=is_placed,
            zone_id=data.get("zone_id"),
        )

    @app.get("/api/rac-placements")
    def rac_placements_list():
        placements = db.list_rac_placements()
        return jsonify(placements=placements, count=len(placements), coordinate_system="threejs-y-up-meters")

    @app.get("/api/rac-placements/<rac_id>")
    def rac_placement_get(rac_id):
        known = set(ds().ids_by_type["RAC"])
        if rac_id not in known:
            return err("NOT_FOUND", f"Unknown RAC id '{rac_id}'.", 404)
        pm = db.get_rac_placement(rac_id)
        if not pm:
            return jsonify(placement=None, rac_id=rac_id, is_placed=False)
        return jsonify(placement=pm)

    @app.post("/api/rac-placements/<rac_id>/validate")
    def rac_placement_validate(rac_id):
        d = ds()
        known = set(d.ids_by_type["RAC"])
        if rac_id not in known:
            return err("NOT_FOUND", f"Unknown RAC id '{rac_id}'.", 404)
        data = body()
        try:
            p = _parse_placement_payload(data)
        except (TypeError, ValueError) as exc:
            return err("INVALID_COORDINATES", f"Invalid numeric coordinate/transform: {exc}", 422)
        if not all(x > 0 for x in (p["scale_x"], p["scale_y"], p["scale_z"])):
            return err("INVALID_SCALE", "Scale values must be positive numbers.", 422)
        fl = db.get_floor_config() or layout.floor()
        gx = float(fl.get("grid_spacing", twin.GRID))
        rot_int = int(round(p["rotation_y"])) % 360
        px, pz = (twin.snap_to_grid(p["position_x"], p["position_z"], gx)
                  if (data.get("auto_snap", True) and p["is_placed"]) else (p["position_x"], p["position_z"]))
        problems = layout.validate(
            {rac_id: dict(x=px, z=pz, rotation=rot_int, placed=p["is_placed"])},
            known,
            grid_override=(gx, gx),
            require_aligned=True,
            floor_override=fl,
        )
        zones_list = db.list_zones()
        matched_zone = None
        if p["is_placed"]:
            matched_zone, all_matches = zones_mod.detect_containing_zone(px, pz, zones_list)
            if p["zone_id"] and matched_zone and matched_zone["id"] != p["zone_id"]:
                problems.append(f"Position ({px:.2f}, {pz:.2f}) is inside zone '{matched_zone['name']}' ({matched_zone['id']}), not '{p['zone_id']}'.")
            elif p["zone_id"] and not matched_zone:
                if len(all_matches) > 1:
                    problems.append(f"Position ({px:.2f}, {pz:.2f}) overlaps multiple zones.")
                else:
                    problems.append(f"Position ({px:.2f}, {pz:.2f}) is outside requested zone '{p['zone_id']}'.")
        return jsonify(
            ok=not problems,
            valid=not problems,
            problems=problems,
            snapped=dict(position_x=px, position_y=p["position_y"], position_z=pz, rotation_y=rot_int),
            detected_zone=dict(id=matched_zone["id"], name=matched_zone["name"], fill_color=matched_zone.get("fill_color")) if matched_zone else None,
        ), (200 if not problems else 422)

    @app.put("/api/rac-placements/<rac_id>")
    def rac_placement_put(rac_id):
        require_edit()
        d = ds()
        known = set(d.ids_by_type["RAC"])
        if rac_id not in known:
            return err("NOT_FOUND", f"Unknown RAC id '{rac_id}'.", 404)
        data = body()
        try:
            p = _parse_placement_payload(data)
        except (TypeError, ValueError) as exc:
            return err("INVALID_COORDINATES", f"Invalid numeric coordinate/transform: {exc}", 422)
        if not all(x > 0 for x in (p["scale_x"], p["scale_y"], p["scale_z"])):
            return err("INVALID_SCALE", "Scale values must be positive numbers.", 422)
        fl = db.get_floor_config() or layout.floor()
        gx = float(fl.get("grid_spacing", twin.GRID))
        rot_int = int(round(p["rotation_y"])) % 360
        auto_snap = bool(data.get("auto_snap", True))
        px, pz = (twin.snap_to_grid(p["position_x"], p["position_z"], gx)
                  if (auto_snap and p["is_placed"]) else (p["position_x"], p["position_z"]))
        res = layout.save(
            {rac_id: dict(x=px, z=pz, rotation=rot_int, placed=p["is_placed"])},
            known,
            grid_override=(gx, gx),
            auto_snap=False,
            floor_override=fl,
        )
        if not res["ok"]:
            return err("INVALID_LAYOUT", "; ".join(res["problems"]), 422, problems=res["problems"])
        zones_list = db.list_zones()
        if p["is_placed"]:
            matched_zone, all_matches = zones_mod.detect_containing_zone(px, pz, zones_list)
            resolved_zid = matched_zone["id"] if matched_zone else None
        else:
            matched_zone, all_matches, resolved_zid = None, [], None
        saved = db.upsert_rac_placement(
            rac_id,
            floor_id=p["floor_id"],
            zone_id=resolved_zid,
            position_x=px,
            position_y=p["position_y"],
            position_z=pz,
            rotation_x=p["rotation_x"],
            rotation_y=float(rot_int),
            rotation_z=p["rotation_z"],
            scale_x=p["scale_x"],
            scale_y=p["scale_y"],
            scale_z=p["scale_z"],
            coordinate_system=p["coordinate_system"],
            is_placed=p["is_placed"],
        )
        z_info = _sync_rac_zone_for_position(rac_id, px, pz, p["is_placed"], zones_list=zones_list)
        _stamp_rac_zones_in_db(sync_workbook=True)
        _twin_log.info(
            "RAC placement saved | rac_id=%s | pos=(%.2f, %.2f, %.2f) | rot_y=%d° | zone=%s | placed=%s",
            rac_id, px, p["position_y"], pz, rot_int, z_info["zone_name"] or "Unassigned", p["is_placed"],
        )
        audit.add(
            "digital-twin",
            "rac.placement.save",
            f"Saved placement for {d.display(rac_id)} at ({px:.2f}, {p['position_y']:.2f}, {pz:.2f}), rot {rot_int}°",
            dict(type="RAC", id=rac_id, display=d.display(rac_id)),
        )
        bus.publish(
            "layout_changed",
            racks=[rac_id],
            zone_updates={rac_id: dict(zone_id=z_info["zone_id"], zone_name=z_info["zone_name"], zone_color=z_info["zone_color"])},
        )
        return jsonify(status="saved", placement=saved, zone_update=z_info)

    @app.get("/api/twin/search")
    def twin_search():
        limit = max(1, min(int(request.args.get("limit", 30)), 100))
        return jsonify(twin.search(ds(), request.args.get("q", ""), acc(), limit, request.args.get("type") or None))

    @app.get("/api/twin/entity/<path:eid>/machines")
    def twin_entity_machines(eid):
        d, a = ds(), acc()
        r = twin.department_machines(d, eid[5:], a) if eid.startswith("dept:") else twin.entity_machines(d, eid, a)
        return jsonify(r) if r else err("NOT_FOUND", f"No entity '{eid}'.", 404)

    @app.get("/api/twin/machine/<mid>")
    def twin_machine(mid):
        r = twin.machine_detail(ds(), mid, acc(), edit_state()["authorised"])
        return jsonify(r) if r else err("NOT_FOUND", f"No machine '{mid}'.", 404)

    @app.route("/api/twin/machine/<mid>", methods=["PUT", "PATCH"])
    def twin_machine_save(mid):
        require_edit()
        data = body()
        for k in ("machine", "persons"):
            if k in data and not isinstance(data[k], dict):
                raise SpecError([dict(code="INVALID_BODY", path=f"/{k}", message=f"{k} must be an object.")])
        if workbook.available:
            res = editing.save_machine(workbook, acc(), mid, data.get("machine"), data.get("persons"),
                                       expected_version=data.get("expected_version"), confirm=bool(data.get("confirm")),
                                       dry_run=bool(data.get("dry_run")), source="digital-twin")
            if res.get("changed") and not data.get("dry_run"):
                _sync_db()
        else:
            try:
                res = db_ops.save_machine(db, store, mid, data.get("machine"), data.get("persons"),
                                          bus=bus, audit=audit, source="digital-twin")
            except KeyError as exc:
                return err("NOT_FOUND", str(exc), 404)
        res["detail"] = twin.machine_detail(ds(), mid, acc(), True)
        res["status"] = "saved" if res.get("changed") else ("unchanged" if not res.get("dry_run") else "dry_run")
        return jsonify(res)

    @app.get("/api/edit/schema")
    def edit_schema():
        return jsonify(dict(editing.editable_schema(ds()), state=edit_state()))

    # ------------------------------------------------------------ guided queries
    @app.get("/api/guided/catalog")
    def guided_catalog():
        return jsonify(guided.catalog(ds()))

    @app.post("/api/guided/run")
    def guided_run():
        data = body()
        d, a = ds(), acc()
        key = (d.version, a.contacts, store.spec_hash(data))
        result, hit = store.cached(("guided",) + key, lambda: guided.run(d, a, str(data.get("entity", "")), str(data.get("operation", "")),
                                                                         data.get("params") or {}, data.get("page")))
        if data.get("record", True):
            storage.add_history(result.get("spec", {}), result["status"], result.get("page", {}).get("total_rows"),
                                result.get("meta", {}).get("elapsed_ms"), store.spec_hash(result.get("spec", {})))
        return jsonify(result)

    # ------------------------------------------------------------ data management
    @app.get("/api/data/info")
    def data_info():
        d = ds()
        rep = {}
        try:
            rep = json.loads((data_path / "validation_report.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        return jsonify(dict(workbook.info(), data_version=d.version, archives=len(racs_mod.list_archives(workbook)), counts={t: len(i) for t, i in d.ids_by_type.items()},
                            validation=dict(status=rep.get("status"), warnings=rep.get("warning_count"), edge_errors=len(rep.get("edge_errors", []))),
                            editing=edit_state()))

    @app.get("/api/data/workbook")
    def data_workbook():
        if not workbook.available:
            return err("NO_WORKBOOK", "Workbook not found.", 404)
        return send_from_directory(wb_path.parent, wb_path.name, as_attachment=True)

    @app.post("/api/data/regenerate")
    def data_regenerate():
        require_edit()
        res = workbook.regenerate()
        _sync_db()
        return jsonify(status="regenerated", **res)

    @app.post("/api/data/restore")
    def data_restore():
        require_edit()
        res = workbook.restore_backup(str(body().get("backup_id", "")))
        _sync_db()
        return jsonify(status="restored", **res)

    # ------------------------------------------------- saved queries / history
    def clean_save(data):
        name = str(data.get("name", "")).strip()
        if not name or len(name) > 120:
            raise SpecError([dict(code="INVALID_NAME", path="/name", message="Name is required (max 120 chars).")])
        check = validate(ds(), data.get("spec"), acc())
        if not check["valid"]:
            raise SpecError(check["issues"])
        return name, check["spec"], str(data.get("description", ""))[:500]

    @app.get("/api/saved")
    def saved_list():
        return jsonify(storage.list_saved())

    @app.post("/api/saved")
    def saved_create():
        name, spec, desc = clean_save(body())
        return jsonify(storage.save(name, spec, desc)), 201

    @app.put("/api/saved/<qid>")
    def saved_update(qid):
        name, spec, desc = clean_save(body())
        q = storage.save(name, spec, desc, qid=qid)
        return jsonify(q) if q else err("NOT_FOUND", "No such saved query.", 404)

    @app.delete("/api/saved/<qid>")
    def saved_delete(qid):
        return (jsonify(status="deleted"), 200) if storage.delete_saved(qid) else err("NOT_FOUND", "No such saved query.", 404)

    @app.get("/api/history")
    def history():
        return jsonify(storage.list_history())

    @app.delete("/api/history")
    def history_clear():
        storage.clear_history()
        return jsonify(status="cleared")

    @app.post("/api/admin/reload")
    def reload_ep():
        require_edit()
        d = store.reload()
        return jsonify(status="reloaded", data_version=d.version)

    # ------------------------------------------------------------ browser workbook editor
    def rac_table():
        return Registry.load(data_path).racs

    def _sheet_order():
        raw = db.get_meta("sheet_order", "[]")
        try:
            data = json.loads(raw or "[]")
            return [str(x) for x in data if isinstance(x, str)]
        except Exception:
            return []

    def _save_sheet_order(order):
        clean = list(dict.fromkeys(str(x) for x in order if isinstance(x, str) and x.strip()))
        db.set_meta("sheet_order", json.dumps(clean, ensure_ascii=False))
        return clean

    def _zone_map():
        return {z["id"]: z for z in db.list_zones()}

    def _enrich_and_order_sheets(payload):
        sheets = list(payload.get("sheets") or [])
        saved_order = _sheet_order()
        rank = {name: i for i, name in enumerate(saved_order)}
        orig_idx = {s["name"]: i for i, s in enumerate(sheets)}
        sheets.sort(key=lambda s: (rank[s["name"]] if s["name"] in rank else len(rank), orig_idx[s["name"]]))
        racks = db.get_rack_layouts()
        zones_by_id = _zone_map()
        for s in sheets:
            rid = s.get("rac_id")
            rl = racks.get(rid) if rid else None
            zid = rl.get("zone_id") if rl else None
            # Fallback: check zones.rac_ids if rack_layouts.zone_id was not populated yet
            if rid and not zid:
                for z in zones_by_id.values():
                    if rid in (z.get("rac_ids") or []):
                        zid = z["id"]
                        break
            z = zones_by_id.get(zid) if zid else None
            s["zone_id"] = z["id"] if z else None
            s["zone_name"] = z["name"] if z else None
            s["zone_color"] = z.get("fill_color") if z else None
        payload["sheets"] = sheets
        return payload

    @app.get("/api/workbook")
    def wb_overview():
        if not workbook.available:
            return err("NO_WORKBOOK", "Workbook not found.", 404)
        payload = _enrich_and_order_sheets(sheets_mod.list_sheets(workbook, rac_table()))
        return jsonify(dict(payload, editing=edit_state(), sync=workbook.sync, data_version=ds().version))

    @app.put("/api/workbook/sheets/order")
    def wb_sheets_reorder():
        require_edit()
        data = body()
        order = data.get("order")
        if not isinstance(order, list):
            return err("INVALID_ORDER", "Expected a list of worksheet names in 'order'.", 422)
        existing = [s["name"] for s in sheets_mod.list_sheets(workbook, rac_table())["sheets"]]
        existing_set = set(existing)
        clean = [str(n) for n in order if isinstance(n, str) and n in existing_set]
        for n in existing:
            if n not in clean:
                clean.append(n)
        saved = _save_sheet_order(clean)
        audit.add("browser-editor", "sheet.reorder", f"Reordered {len(saved)} worksheet tab(s)")
        bus.publish("layout_changed", sheet_order=saved)
        return jsonify(status="ok", order=saved)

    @app.get("/api/workbook/sheet/<path:name>")
    def wb_sheet(name):
        return jsonify(sheets_mod.read_sheet(workbook, name))

    @app.post("/api/workbook/save")
    def wb_save():
        require_edit()
        data = body()
        # Capture previous ZONE cell value per RAC worksheet to detect manual ZONE edits.
        prev_zones_by_sheet = {}
        if workbook.available and isinstance(data.get("sheets"), list):
            try:
                wb_ro, _, _ = sheets_mod._workbooks(workbook)
                for sh in data["sheets"]:
                    sn = str(sh.get("name") or "")
                    if sn in wb_ro.sheetnames and not sn.startswith("_"):
                        prev_zones_by_sheet[sn] = racs_mod.get_sheet_zone_value(wb_ro[sn])
            except Exception:
                pass
        res = sheets_mod.save_changes(workbook, data)
        unplaced_racs = []
        if res.get("changed"):
            # Detect any RAC worksheet whose ZONE value was modified by the user.
            zone_edited_sheets = []
            try:
                wb_after, _, _ = sheets_mod._workbooks(workbook)
                for sn, prev_val in prev_zones_by_sheet.items():
                    if sn in wb_after.sheetnames:
                        new_val = racs_mod.get_sheet_zone_value(wb_after[sn])
                        if (new_val or "").strip().casefold() != (prev_val or "").strip().casefold():
                            zone_edited_sheets.append(sn)
            except Exception:
                pass
            _sync_db()
            if zone_edited_sheets:
                zone_updates = {}
                r_tbl = rac_table()
                for sn in zone_edited_sheets:
                    rid = next((k for k, v in r_tbl.items() if v.get("sheet") == sn and v.get("status") == "active"), None)
                    if not rid:
                        continue
                    # Unplace RAC from 3D Digital Twin and clear its zone association.
                    # Final zone assignment is confirmed only by physical placement in 3D.
                    layout.save({rid: dict(x=0, z=0, rotation=0, placed=False)}, set(ds().ids_by_type["RAC"]), auto_snap=False)
                    db.save_rack_layout(rid, 0, 0, 0, False)
                    db.set_rack_zone(rid, None)
                    for z_rec in db.list_zones():
                        cur_ids = list(z_rec.get("rac_ids") or [])
                        if rid in cur_ids:
                            z_rec["rac_ids"] = [x for x in cur_ids if x != rid]
                            db.save_zone(z_rec["id"], z_rec["name"], z_rec)
                    zone_updates[rid] = dict(zone_id=None, zone_name=None, zone_color=None)
                    unplaced_racs.append(dict(rac_id=rid, sheet=sn))
                    audit.add("browser-editor", "rac.zone_unplace",
                              f"ZONE edited in worksheet '{sn}': moved to Unplaced RACs for 3D placement",
                              dict(type="RAC", id=rid, display=sn))
                if unplaced_racs:
                    _stamp_rac_zones_in_db(sync_workbook=True)
                    bus.publish("layout_changed", racks=[u["rac_id"] for u in unplaced_racs], zone_updates=zone_updates)
        res["status"] = res.get("status") or "saved"
        res["warnings"] = res.get("warnings", [])
        if unplaced_racs:
            res["unplaced_racs"] = unplaced_racs
            res["warnings"].append(
                f"{len(unplaced_racs)} RAC(s) moved to Unplaced RACs in the 3D Digital Twin: "
                + ", ".join(u["sheet"] for u in unplaced_racs)
                + ". Place each RAC inside the desired zone in 3D to confirm its zone assignment."
            )
        return jsonify(res)

    @app.post("/api/workbook/sheets")
    def wb_sheet_create():
        require_edit()
        data = body()
        zone_id = str(data.get("zone_id") or "").strip() or None
        zone_rec = None
        if zone_id is not None:
            zone_rec = db.get_zone(zone_id)
            if not zone_rec:
                return err("INVALID_ZONE", f"Selected zone '{zone_id}' does not exist in the 3D Digital Twin.", 422)
        res = racs_mod.create_rac(workbook, str(data.get("name", "")), data.get("total_u", 42), source=str(data.get("source") or "browser-editor"),
                                  expected_revision=data.get("base_revision"))
        _sync_db()
        rid = res.get("rac_id")
        if rid:
            # Always register a newly created RAC as explicitly unplaced in 3D regardless of provisional zone.
            known_racks = set(ds().ids_by_type["RAC"])
            if rid in known_racks:
                layout.save({rid: dict(x=0, z=0, rotation=0, placed=False)}, known_racks, auto_snap=False)
            db.save_rack_layout(rid, 0, 0, 0, False, zone_id=zone_id if zone_rec else None)
        if rid and zone_id and zone_rec:
            db.set_rack_zone(rid, zone_id)
            cur_zone = db.get_zone(zone_id) or zone_rec
            rac_ids = list(dict.fromkeys([*(cur_zone.get("rac_ids") or []), rid]))
            cur_zone["rac_ids"] = rac_ids
            db.save_zone(zone_id, cur_zone["name"], cur_zone)
            _stamp_rac_zones_in_db(sync_workbook=True)
            bus.publish("layout_changed", zone_id=zone_id, rac_id=rid)
            res["zone_id"] = zone_id
            res["zone_name"] = cur_zone["name"]
            res["zone_color"] = cur_zone.get("fill_color")
        elif rid:
            _stamp_rac_zones_in_db(sync_workbook=False)
            bus.publish("layout_changed", rac_id=rid)
        res["placed"] = False
        return jsonify(res), 201

    def rac_for_sheet(name):
        for rid, r in rac_table().items():
            if r.get("sheet") == name and r.get("status") == "active":
                return rid
        raise EditError("NOT_FOUND", f"No RAC worksheet '{name}'.", 404)

    @app.put("/api/workbook/sheets/<path:name>")
    def wb_sheet_rename(name):
        require_edit()
        data = body()
        new_name = str(data.get("new_name", "")).strip()
        res = racs_mod.update_rac(workbook, rac_for_sheet(name), name=new_name,
                                  source="browser-editor", expected_revision=data.get("base_revision"))
        _sync_db()
        cur_order = _sheet_order()
        if cur_order and name in cur_order and new_name:
            _save_sheet_order([new_name if x == name else x for x in cur_order])
        return jsonify(res)

    @app.delete("/api/workbook/sheets/<path:name>")
    def wb_sheet_delete(name):
        require_edit()
        res = racs_mod.delete_rac(workbook, rac_for_sheet(name), confirm=request.args.get("confirm") == "1",
                                  source="browser-editor", expected_revision=request.args.get("base_revision"))
        _sync_db()
        cur_order = _sheet_order()
        if cur_order and name in cur_order:
            _save_sheet_order([x for x in cur_order if x != name])
        return jsonify(res)

    @app.get("/api/workbook/archives")
    def wb_archives():
        return jsonify(racs_mod.list_archives(workbook))

    @app.post("/api/workbook/archives/<archive_id>/restore")
    def wb_restore_archive(archive_id):
        require_edit()
        res = racs_mod.restore_rac(workbook, archive_id, source=str(body().get("source") or "browser-editor"))
        _sync_db()
        return jsonify(res)

    # ------------------------------------------------------------ synchronisation / events / audit
    @app.get("/api/events")
    def sse():
        q = bus.subscribe()

        def stream():
            try:
                yield "retry: 3000\n\n"
                yield f"data: {json.dumps(dict(kind='hello', revision=workbook.revision(), data_version=ds().version))}\n\n"
                while True:
                    try:
                        ev = q.get(timeout=15)
                        yield f"id: {ev['id']}\ndata: {json.dumps(ev)}\n\n"
                    except Exception:           # queue.Empty -> keep the connection alive
                        yield ": keep-alive\n\n"
            finally:
                bus.unsubscribe(q)

        resp = Response(stream_with_context(stream()), mimetype="text/event-stream")
        resp.headers["Cache-Control"] = "no-cache"
        resp.headers["X-Accel-Buffering"] = "no"
        return resp

    @app.get("/api/sync/status")
    def sync_status():
        return jsonify(dict(revision=workbook.revision(), known_revision=workbook.known_hash, in_sync=workbook.revision() == workbook.known_hash,
                            open_in_excel=workbook.open_in_excel(), data_version=ds().version, sync=dict(workbook.sync, error_hash=None),
                            watching=bool(watcher._thread and watcher._thread.is_alive())))

    @app.post("/api/sync/check")
    def sync_check():
        """Look for an external change right now (the watcher does this every second)."""
        require_edit()
        if workbook.revision() == workbook.known_hash:
            return jsonify(status="in_sync", revision=workbook.revision())
        workbook.sync["error_hash"] = None
        res = workbook.sync_external()
        return jsonify(status="synced", revision=res.get("revision"), data_version=res.get("data_version"))

    @app.get("/api/audit")
    def audit_list():
        a = request.args
        return jsonify(audit.list(a.get("since"), a.get("until"), a.get("action"), a.get("source"), a.get("entity_type"),
                                  min(int(a.get("limit", 200)), 5000)))

    @app.get("/api/reports/activity")
    def activity_report():
        a = request.args
        flt = {k: a.get(k) for k in ("since", "until", "action", "source", "entity_type") if a.get(k)}
        events = audit.list(limit=5000, **flt)
        fmt = (a.get("format") or "xlsx").lower()
        if fmt == "xlsx":
            data, mime = reports.activity_xlsx(events, flt), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        elif fmt == "pdf":
            data, mime = reports.activity_pdf(events, flt), "application/pdf"
        else:
            return err("BAD_FORMAT", "format must be xlsx or pdf.")
        return download(data, reports.safe_filename("infrastructure_activity", fmt), mime)

    def download(data: bytes, filename: str, mime: str):
        import io as _io
        resp = send_file(_io.BytesIO(data), mimetype=mime, as_attachment=True, download_name=filename)
        resp.headers["Content-Length"] = str(len(data))
        return resp

    # ------------------------------------------------------------ RAC / machine / person / entity management
    @app.get("/api/racs")
    def racs_list():
        d = ds()
        sc, _ = store.cached(("scene", d.version, layout.path.stat().st_mtime_ns if layout.path.exists() else 0),
                             lambda: twin.build_scene(d, layout))
        active = [dict(id=r["id"], name=r["name"], sheet=r.get("sheet"), total_u=r["total_u"], used_u=r["used_u"], remaining_u=r.get("remaining_u"),
                       machines=len(r["machine_ids"]), placed=r["layout"]["placed"], status="active") for r in sc["racks"]]
        archived = [dict(id=i, name=v.get("sheet"), status="archived", archived=v.get("archived")) for i, v in rac_table().items()
                    if v.get("status") == "archived"]
        return jsonify(dict(racs=active, archived=archived, archives=racs_mod.list_archives(workbook), unplaced=sc["unplaced"]))

    @app.post("/api/racs")
    def rac_create():
        require_edit()
        data = body()
        if workbook.available:
            res = racs_mod.create_rac(workbook, str(data.get("name", "")), data.get("total_u", 42), source="digital-twin",
                                      expected_revision=data.get("base_revision"))
            _sync_db()
            return jsonify(res), 201
        try:
            return jsonify(db_ops.create_rac(db, store, str(data.get("name", "")), data.get("total_u", 42),
                                             bus=bus, audit=audit, source="digital-twin")), 201
        except ValueError as exc:
            return err("INVALID_RAC", str(exc), 422)

    @app.patch("/api/racs/<rid>")
    def rac_update(rid):
        require_edit()
        data = body()
        if workbook.available:
            res = racs_mod.update_rac(workbook, rid, name=data.get("name"), total_u=data.get("total_u"), source="digital-twin",
                                      expected_revision=data.get("base_revision"))
            _sync_db()
            return jsonify(res)
        try:
            return jsonify(db_ops.update_rac(db, store, rid, name=data.get("name"), total_u=data.get("total_u"),
                                             bus=bus, audit=audit, source="digital-twin"))
        except KeyError as exc:
            return err("NOT_FOUND", str(exc), 404)
        except ValueError as exc:
            return err("INVALID_RAC", str(exc), 422)

    @app.delete("/api/racs/<rid>")
    def rac_delete(rid):
        require_edit()
        if workbook.available:
            res = racs_mod.delete_rac(workbook, rid, confirm=request.args.get("confirm") == "1", source="digital-twin")
            _sync_db()
            return jsonify(res)
        try:
            return jsonify(db_ops.delete_rac(db, store, rid, bus=bus, audit=audit, source="digital-twin"))
        except KeyError as exc:
            return err("NOT_FOUND", str(exc), 404)

    @app.post("/api/machines")
    def machine_create():
        require_edit()
        data = body()
        for k in ("machine", "person", "power"):
            if k in data and not isinstance(data[k], dict):
                raise SpecError([dict(code="INVALID_BODY", path=f"/{k}", message=f"{k} must be an object.")])
        if workbook.available:
            res = racs_mod.create_machine(workbook, str(data.get("rac_id", "")), data.get("machine"), data.get("person"), data.get("power"),
                                          u_bottom=data.get("u_bottom"), u_size=data.get("u_size"), source="digital-twin",
                                          expected_revision=data.get("base_revision"), create_missing=bool(data.get("create_missing")))
            _sync_db()
            return jsonify(res), 201
        try:
            res = db_ops.create_machine(db, store, str(data.get("rac_id", "")), data.get("machine"), data.get("person"),
                                        data.get("power"), u_bottom=data.get("u_bottom"), u_size=data.get("u_size"),
                                        bus=bus, audit=audit, source="digital-twin")
            return jsonify(res), 201
        except ValueError as exc:
            return err("INVALID_MACHINE", str(exc), 422)

    @app.delete("/api/machines/<mid>")
    def machine_delete(mid):
        require_edit()
        if workbook.available:
            res = racs_mod.delete_machine(workbook, mid, confirm=request.args.get("confirm") == "1", source="digital-twin")
            _sync_db()
            return jsonify(res)
        try:
            return jsonify(db_ops.delete_machine(db, store, mid, bus=bus, audit=audit, source="digital-twin"))
        except KeyError as exc:
            return err("NOT_FOUND", str(exc), 404)

    @app.post("/api/machines/<mid>/move")
    def machine_move(mid):
        require_edit()
        data = body()
        if workbook.available:
            res = racs_mod.move_machine(workbook, mid, rac_id=data.get("rac_id"), u_bottom=data.get("u_bottom"), source="digital-twin",
                                        expected_revision=data.get("base_revision"))
            _sync_db()
            return jsonify(res)
        try:
            return jsonify(db_ops.move_machine(db, store, mid, rac_id=data.get("rac_id"), u_bottom=data.get("u_bottom"),
                                               bus=bus, audit=audit, source="digital-twin"))
        except KeyError as exc:
            return err("NOT_FOUND", str(exc), 404)

    @app.post("/api/machines/<mid>/persons")
    def person_add(mid):
        require_edit()
        if workbook.available:
            res = racs_mod.add_person(workbook, mid, body().get("person") or {}, source="digital-twin")
            _sync_db()
            return jsonify(res), 201
        try:
            return jsonify(db_ops.add_person(db, store, mid, body().get("person") or {}, bus=bus, audit=audit, source="digital-twin")), 201
        except KeyError as exc:
            return err("NOT_FOUND", str(exc), 404)

    @app.delete("/api/persons/<pid>")
    def person_delete(pid):
        require_edit()
        if workbook.available:
            res = racs_mod.remove_person(workbook, pid, confirm=request.args.get("confirm") == "1", source="digital-twin")
            _sync_db()
            return jsonify(res)
        try:
            return jsonify(db_ops.delete_person(db, store, pid, bus=bus, audit=audit, source="digital-twin"))
        except KeyError as exc:
            return err("NOT_FOUND", str(exc), 404)

    @app.put("/api/departments")
    def department_rename():
        require_edit()
        data = body()
        if workbook.available:
            res = racs_mod.rename_department(workbook, str(data.get("old", "")), str(data.get("new", "")), source="digital-twin")
            _sync_db()
            return jsonify(res)
        try:
            return jsonify(db_ops.rename_department(db, store, str(data.get("old", "")), str(data.get("new", "")),
                                                    bus=bus, audit=audit, source="digital-twin"))
        except ValueError as exc:
            return err("INVALID_DEPARTMENT", str(exc), 422)

    @app.post("/api/infra/<etype>")
    def infra_upsert(etype):
        require_edit()
        data = body()
        if workbook.available:
            res = racs_mod.upsert_entity(workbook, etype, str(data.get("name", "")), data.get("attributes"), data.get("rac"), data.get("links"),
                                         source="digital-twin")
            _sync_db()
            return jsonify(res), 201
        try:
            return jsonify(db_ops.upsert_infra(db, store, etype, str(data.get("name", "")), data.get("attributes"),
                                               bus=bus, audit=audit, source="digital-twin")), 201
        except ValueError as exc:
            return err("INVALID_ENTITY", str(exc), 422)

    @app.put("/api/infra/<etype>/<eid>")
    def infra_rename(etype, eid):
        require_edit()
        if workbook.available:
            res = racs_mod.rename_entity(workbook, etype.upper(), eid, str(body().get("name", "")), source="digital-twin")
            _sync_db()
            return jsonify(res)
        try:
            return jsonify(db_ops.rename_infra(db, store, etype.upper(), eid, str(body().get("name", "")),
                                               bus=bus, audit=audit, source="digital-twin"))
        except KeyError as exc:
            return err("NOT_FOUND", str(exc), 404)

    @app.delete("/api/infra/<etype>/<eid>")
    def infra_delete(etype, eid):
        require_edit()
        if workbook.available:
            res = racs_mod.delete_entity(workbook, etype.upper(), eid, confirm=request.args.get("confirm") == "1", source="digital-twin")
            _sync_db()
            return jsonify(res)
        try:
            return jsonify(db_ops.delete_infra(db, store, etype.upper(), eid, bus=bus, audit=audit, source="digital-twin"))
        except KeyError as exc:
            return err("NOT_FOUND", str(exc), 404)

    @app.get("/api/metadata")
    def metadata_get():
        return jsonify(dict(metadata_mod.definitions(ds(), overrides), overrides=overrides.reload()))

    @app.put("/api/metadata/overrides")
    def metadata_put():
        require_edit()
        try:
            clean = overrides.save(body())
        except (ValueError, re.error) as exc:
            return err("INVALID_METADATA", str(exc), 422)
        audit.add("api", "metadata.update", "Metadata rules updated")
        return jsonify(status="saved", overrides=clean)

    # ------------------------------------------------------------ independent DB & optional Excel import
    @app.get("/api/db/info")
    def db_info():
        return jsonify(db.info() | dict(workbook_available=workbook.available, editing=edit_state()))

    @app.post("/api/db/backup")
    def db_backup():
        require_edit()
        res = db.backup(storage_path / "backups")
        audit.add("api", "db.backup", f"SQLite backup created: {res['id']}", detail=res)
        return jsonify(status="backed_up", **res)

    @app.post("/api/import/excel")
    def import_excel():
        require_edit()
        import tempfile
        tmp_file = None
        try:
            if "file" in request.files:
                f = request.files["file"]
                if not f.filename or not f.filename.lower().endswith(".xlsx"):
                    return err("INVALID_FILE", "Upload a .xlsx Excel workbook.", 422)
                fd, tpath = tempfile.mkstemp(suffix=".xlsx", prefix="iitm_upload_")
                os.close(fd)
                tmp_file = Path(tpath)
                f.save(str(tmp_file))
                target = tmp_file
            else:
                data = body()
                p = Path(data.get("path") or wb_path)
                if not p.exists():
                    return err("NO_WORKBOOK", f"Workbook not found: {p}", 404)
                target = p
            summary = import_excel_to_db(target, db, data_dir=data_path)
            store.reload()
            audit.add("api", "import.excel", f"Imported {summary['source']}", detail=summary)
            bus.publish("data_changed", data_version=summary["data_version"], source="import")
            return jsonify(summary)
        finally:
            if tmp_file and tmp_file.exists():
                tmp_file.unlink(missing_ok=True)

    # ------------------------------------------------------------ interactive floor zones
    @app.get("/api/twin/walls")
    def walls_get():
        return jsonify(dict(walls=db.list_custom_walls()))

    @app.put("/api/twin/walls")
    def walls_put():
        require_edit()
        data = body()
        raw_walls = data.get("walls")
        if not isinstance(raw_walls, list):
            return err("INVALID_WALLS", "walls must be a list of wall segments.", 422)
        try:
            saved = db.replace_custom_walls(raw_walls)
        except (KeyError, TypeError, ValueError) as exc:
            return err("INVALID_WALLS", str(exc), 422)
        audit.add("digital-twin", "walls.update", f"Saved {len(saved)} custom partition wall(s)")
        bus.publish("layout_changed", walls=len(saved))
        return jsonify(status="saved", **zones_mod.build_zones_payload(db))

    @app.get("/api/twin/zones")
    def zones_list():
        return jsonify(zones_mod.build_zones_payload(db))

    @app.post("/api/twin/zones")
    def zone_create():
        require_edit()
        data = body()
        existing = db.list_zones()
        zid = db.next_zone_id()
        default_name = f"Zone {len(existing) + 1}"
        try:
            z = zones_mod.normalize_zone(data, zid, default_name, color_idx=len(existing))
        except (ValueError, TypeError) as exc:
            return err("INVALID_ZONE", str(exc), 422)
        saved = db.save_zone(zid, z["name"], z)
        _sync_all_placed_rac_zones()
        saved = db.get_zone(zid) or saved
        _stamp_rac_zones_in_db(sync_workbook=True)
        audit.add("digital-twin", "zone.create", f"Created floor zone '{saved['name']}' ({saved['metrics']['area_sqft']:g} sq ft, {saved['metrics']['total_tiles']} tiles)",
                  dict(type="ZONE", id=zid, display=saved["name"]))
        bus.publish("layout_changed", zone_id=zid)
        return jsonify(status="created", zone=saved, **zones_mod.build_zones_payload(db)), 201

    @app.get("/api/twin/zones/<zid>")
    def zone_get(zid):
        z = db.get_zone(zid)
        if not z:
            return err("NOT_FOUND", f"No zone '{zid}'.", 404)
        z["metrics"] = zones_mod.calculate_tiles(z.get("points") or [], float(z.get("tile_w_ft", zones_mod.DEFAULT_TILE_FT)), float(z.get("tile_l_ft", zones_mod.DEFAULT_TILE_FT)))
        return jsonify(z)

    @app.patch("/api/twin/zones/<zid>")
    def zone_update(zid):
        require_edit()
        cur = db.get_zone(zid)
        if not cur:
            return err("NOT_FOUND", f"No zone '{zid}'.", 404)
        data = body()
        merged = dict(cur)
        for k in ("name", "points", "tile_w_ft", "tile_l_ft", "grid_visible", "grid_color", "grid_opacity",
                  "fill_color", "fill_opacity", "wall_visible", "wall_height", "wall_thickness", "wall_color", "rac_ids"):
            if k in data:
                merged[k] = data[k]
        if ("width_ft" in data or "length_ft" in data) and "points" not in data:
            w_ft = float(data["width_ft"]) if data.get("width_ft") is not None else None
            l_ft = float(data["length_ft"]) if data.get("length_ft") is not None else None
            merged["points"] = zones_mod.scale_polygon_to_dimensions(merged["points"], w_ft, l_ft)
        try:
            z = zones_mod.normalize_zone(merged, zid, cur["name"])
        except (ValueError, TypeError) as exc:
            return err("INVALID_ZONE", str(exc), 422)
        if "points" in data or "width_ft" in data or "length_ft" in data:
            fl = db.get_floor_config() or layout.floor()
            others = [oz for oz in db.list_zones() if oz["id"] != zid]
            prob = zones_mod.validate_zone_placement(z["points"], fl, others)
            if prob:
                return err("INVALID_ZONE", prob, 422)
        saved = db.save_zone(zid, z["name"], z)
        if "points" in data or "width_ft" in data or "length_ft" in data:
            _sync_all_placed_rac_zones()
            saved = db.get_zone(zid) or saved
        if "name" in data or "points" in data or "width_ft" in data or "length_ft" in data:
            _stamp_rac_zones_in_db(sync_workbook=True)
        audit.add("digital-twin", "zone.update", f"Updated floor zone '{saved['name']}'", dict(type="ZONE", id=zid, display=saved["name"]))
        bus.publish("layout_changed", zone_id=zid)
        return jsonify(status="updated", zone=saved, **zones_mod.build_zones_payload(db))

    @app.delete("/api/twin/zones/<zid>")
    def zone_delete(zid):
        require_edit()
        cur = db.get_zone(zid)
        if not cur:
            return err("NOT_FOUND", f"No zone '{zid}'.", 404)
        json_body = request.get_json(silent=True)
        reassign_to = str(request.args.get("reassign_to") or (json_body.get("reassign_to") if isinstance(json_body, dict) else "") or "").strip() or None
        affected = set(cur.get("rac_ids") or [])
        for rid, rl in db.get_rack_layouts().items():
            if rl.get("zone_id") == zid:
                affected.add(rid)
        affected_list = sorted(affected)
        reassigned_name = None
        zone_updates = {}
        if reassign_to:
            if reassign_to == zid:
                return err("INVALID_ZONE", "Cannot reassign RACs to the zone being deleted.", 422)
            target = db.get_zone(reassign_to)
            if not target:
                return err("INVALID_ZONE", f"Target zone '{reassign_to}' does not exist.", 422)
            for rid in affected_list:
                db.set_rack_zone(rid, reassign_to)
                zone_updates[rid] = dict(zone_id=reassign_to, zone_name=target["name"], zone_color=target.get("fill_color"))
            target["rac_ids"] = list(dict.fromkeys([*(target.get("rac_ids") or []), *affected_list]))
            db.save_zone(reassign_to, target["name"], target)
            reassigned_name = target["name"]
        else:
            # No reassignment target: unplace all affected RACs and move them to Unplaced RACs.
            # Never delete RAC records, worksheets, machines, or electrical relationships.
            known_racks = set(ds().ids_by_type["RAC"])
            for rid in affected_list:
                if rid in known_racks:
                    layout.save({rid: dict(x=0, z=0, rotation=0, placed=False)}, known_racks, auto_snap=False)
                db.save_rack_layout(rid, 0, 0, 0, False)
                db.set_rack_zone(rid, None)
                zone_updates[rid] = dict(zone_id=None, zone_name=None, zone_color=None)
        db.delete_zone(zid)
        _stamp_rac_zones_in_db(sync_workbook=True)
        detail = f"reassigned {len(affected_list)} RAC(s) to '{reassigned_name}'" if reassigned_name else f"unplaced and detached {len(affected_list)} RAC(s); infrastructure preserved"
        audit.add("digital-twin", "zone.delete", f"Deleted floor zone '{cur['name']}' ({detail})",
                  dict(type="ZONE", id=zid, display=cur["name"]))
        bus.publish("layout_changed", zone_id=zid, reassigned_to=reassign_to, zone_updates=zone_updates)
        return jsonify(status="deleted", id=zid, affected_racs=affected_list, unplaced_racs=[] if reassign_to else affected_list, reassigned_to=reassign_to, **zones_mod.build_zones_payload(db))

    @app.post("/api/twin/zones/<zid>/assign-rac")
    def zone_assign_rac(zid):
        require_edit()
        cur = db.get_zone(zid)
        if not cur:
            return err("NOT_FOUND", f"No zone '{zid}'.", 404)
        data = body()
        rac_id = str(data.get("rac_id") or "")
        assigned = bool(data.get("assigned", True))
        if not rac_id:
            return err("INVALID_RAC", "rac_id is required.", 422)
        rac_ids = list(cur.get("rac_ids") or [])
        if assigned and rac_id not in rac_ids:
            rac_ids.append(rac_id)
            db.set_rack_zone(rac_id, zid)
        elif not assigned and rac_id in rac_ids:
            rac_ids.remove(rac_id)
            db.set_rack_zone(rac_id, None)
        cur["rac_ids"] = rac_ids
        saved = db.save_zone(zid, cur["name"], cur)
        bus.publish("layout_changed", zone_id=zid)
        return jsonify(status="updated", zone=saved, **zones_mod.build_zones_payload(db))

    # ------------------------------------------------------------ floor + 3D export
    @app.get("/api/twin/floor")
    def floor_get():
        fl = db.get_floor_config() or layout.floor()
        return jsonify(fl | dict(limits=twin.FLOOR_LIMITS, materials=list(twin.FLOOR_MATERIALS)))

    @app.put("/api/twin/floor")
    def floor_put():
        require_edit()
        data = body()
        res = layout.save_floor(data, ds().ids_by_type["RAC"])
        if not res["ok"]:
            return err("INVALID_FLOOR", " ".join(res["problems"]), 422, problems=res["problems"])
        fl = res["floor"]
        db.save_floor_config(fl)
        audit.add("digital-twin", "floor.update",
                  f"Floor updated ({fl.get('shape', 'rectangle')}: {fl['width']:g} x {fl['length']:g} m, thickness {fl.get('thickness', 0.15):g} m, elevation {fl.get('elevation', 0):g} m)",
                  detail=fl)
        bus.publish("layout_changed", floor=fl)
        return jsonify(status="saved", floor=fl)

    @app.get("/api/twin/export")
    def twin_export():
        a = request.args
        d = ds()
        scene = twin.build_scene(d, layout)
        zp = zones_mod.build_zones_payload(db)
        scene["zones"] = zp["zones"]
        scene["walls"] = zp["walls"]
        rac_ids = [x for x in (a.get("racs") or "").split(",") if x] or None
        include = {k: a.get(k) != "0" for k in ("machines", "pdus", "floor") if a.get(k) is not None}
        if a.get("cables") is not None:
            include["cables"] = a.get("cables") == "1"
        try:
            res = export3d.export(scene, layout, a.get("format", "obj"), a.get("scope", "arena"), rac_ids, a.get("unit") or None,
                                  float(a.get("scale", 1.0)), include, split=a.get("split") == "1", fuse_solids=a.get("fuse") != "0")
        except KeyError as exc:
            return err("NOT_FOUND", f"Unknown RAC: {exc}", 404)
        except ValueError as exc:
            return err("INVALID_EXPORT", str(exc), 422)
        audit.add("api", "export.3d", f"{res['filename']} exported", detail=res["report"] | dict(scope=a.get("scope", "arena")))
        resp = download(res["data"], res["filename"], res["mimetype"])
        resp.headers["X-Export-Report"] = json.dumps({k: v for k, v in res["report"].items() if k != "warnings"}) 
        resp.headers["X-Export-Warnings"] = json.dumps(res["report"]["warnings"])
        resp.headers["Access-Control-Expose-Headers"] = "X-Export-Report, X-Export-Warnings, Content-Disposition"
        return resp

    # ------------------------------------------------------------ query reports
    @app.post("/api/query/report")
    def query_report():
        data = body()
        spec = data.get("spec")
        if spec is None:
            raise SpecError([dict(code="MISSING_SPEC", path="/spec", message="Body needs a 'spec' object.")])
        fmt = str(data.get("format", "xlsx")).lower()
        if fmt not in ("xlsx", "pdf"):
            return err("BAD_FORMAT", "format must be xlsx or pdf.")
        d, a = ds(), acc()
        page = dict(offset=0, size=config.LIMITS["max_page_size"])
        result = execute(d, spec, a, dict(offset=0, size=1000), False)
        if result.get("status") in ("ambiguous", "invalid", "error"):
            return jsonify(result), 400
        rows = list(result.get("rows", []))
        total = result.get("page", {}).get("total_rows", len(rows))
        off = len(rows)
        while off < min(total, reports.MAX_REPORT_ROWS):
            nxt = execute(d, spec, a, dict(offset=off, size=1000), False)
            more = nxt.get("rows", [])
            if not more:
                break
            rows += more
            off += len(more)
        result["rows"] = rows
        result["page"] = dict(result.get("page", {}), returned=len(rows))
        result["meta"] = dict(result.get("meta", {}), data_version=d.version)
        schema = schema_mod.build_schema(d)
        name = str(data.get("name") or spec.get("title") or "query")
        if fmt == "xlsx":
            blob, mime = reports.query_xlsx(result.get("spec", spec), result, name, schema), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        else:
            blob, mime = reports.query_pdf(result.get("spec", spec), result, name, schema), "application/pdf"
        audit.add("api", "report.query", f"Query report '{name}' ({fmt}) generated", detail=dict(rows=len(rows)))
        return download(blob, reports.safe_filename(name, fmt), mime)

    # ---------------------------------------------------------------- static
    @app.get("/legacy/<path:name>")
    def legacy(name):
        return send_from_directory(ROOT / "legacy", name)

    @app.get("/legacy/data/<path:name>")
    def legacy_data(name):
        return send_from_directory(ROOT / "data", name)

    @app.get("/assets/<path:name>")
    def assets(name):
        target = (assets_dir / name).resolve()
        if not assets_dir.exists() or assets_dir.resolve() not in target.parents or not target.is_file():
            return Response("Not found", 404, mimetype="text/plain")      # never index.html for a missing asset
        return _send_asset(assets_dir, name)

    @app.get("/", defaults={"path": ""})
    @app.get("/<path:path>")
    def spa(path):
        if path.startswith("api/"):
            return err("NOT_FOUND", "Unknown API endpoint.", 404)
        if path.startswith("assets/"):
            return Response("Not found", 404, mimetype="text/plain")
        if static.exists():
            target = (static / path).resolve()
            if path and target.is_file() and static in target.parents:
                return _send_asset(static, path)
            if path and Path(path).suffix.lower() in _MIME_TYPES:
                return Response("Not found", 404, mimetype="text/plain")
            index = static / "index.html"
            if index.is_file():
                return _send_asset(static, "index.html")
        return ("Frontend not built. Run `npm install && npm run build` in ./frontend "
                "(or use the Vite dev server). The API is available under /api.", 200)

    return app
