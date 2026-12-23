"""Flask API + static frontend host.

All calculations happen server-side through backend.engine; the React frontend only
renders what this API returns.
"""
from __future__ import annotations

import hmac
import mimetypes
import os
from pathlib import Path

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("application/javascript", ".mjs")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("application/json", ".json")
mimetypes.add_type("image/svg+xml", ".svg")

from flask import Flask, jsonify, request, send_from_directory

from . import access as access_mod
from . import config, explorer, overview as overview_mod, schema as schema_mod
from .dataset import DatasetError
from .engine import execute, validate
from .presets import presets
from .quality import run_quality
from .spec import SpecError
from .storage import QueryStorage
from .store import DataStore
from .integration import snapshot as integration_snapshot, update_from_workbook

ROOT = Path(__file__).resolve().parent.parent


def create_app(data_dir=None, storage_dir=None, static_dir=None) -> Flask:
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 1 * 1024 * 1024
    store = DataStore(data_dir or os.environ.get("IITM_DATA_DIR") or ROOT / "data")
    storage = QueryStorage(storage_dir or os.environ.get("IITM_STORAGE_DIR") or ROOT / "storage")
    static = Path(static_dir or ROOT / "frontend" / "dist")
    app.extensions["store"], app.extensions["storage"] = store, storage

    def acc():
        return access_mod.from_headers(request.headers)

    def ds():
        return store.get()

    def err(code, message, status=400, **extra):
        return jsonify(dict(status="error", code=code, message=message, **extra)), status

    @app.after_request
    def headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.errorhandler(SpecError)
    def on_spec_error(e):
        return jsonify(dict(status="invalid", issues=e.issues)), 400

    @app.errorhandler(DatasetError)
    def on_dataset_error(e):
        return err("DATASET_ERROR", str(e), 500)

    @app.errorhandler(413)
    def too_big(_):
        return err("REQUEST_TOO_LARGE", "Request body exceeds 1 MB.", 413)

    @app.errorhandler(404)
    def not_found(_):
        if request.path.startswith("/api/"):
            return err("NOT_FOUND", "Unknown API endpoint.", 404)
        return "Not found", 404

    def body():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise SpecError([dict(code="INVALID_JSON", path="", message="Body must be a JSON object.")])
        return data

    # ------------------------------------------------------------------ meta
    @app.get("/api/health")
    def health():
        d = ds()
        return jsonify(status="ok", data_version=d.version, contacts_visible=acc().contacts,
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
        if info["sensitive"] and not acc().contacts:
            return err("FIELD_RESTRICTED", "Contact fields require authorised access.", 403)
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

    # ---------------------------------------------------------- 3D integration
    @app.get("/api/3d/snapshot")
    def twin_snapshot():
        """Single cached projection for the 3D client; contact fields stay masked."""
        return jsonify(integration_snapshot(ds(), acc().contacts))

    @app.patch("/api/3d/machines/<machine_id>")
    def twin_update_machine(machine_id):
        """Persist 3D panel edits through the Excel source workbook."""
        import hmac
        expected = os.environ.get("IITM_EDIT_TOKEN", "")
        supplied = request.headers.get("X-Edit-Token", "")
        if expected and (not supplied or not hmac.compare_digest(expected.encode(), supplied.encode())):
            return err("EDIT_FORBIDDEN", "A valid X-Edit-Token is required to edit infrastructure records.", 403)
        payload = body()
        current = ds()
        if not current.has(machine_id) or current.type(machine_id) != "MACHINE":
            return err("NOT_FOUND", f"Machine '{machine_id}' was not found.", 404)
        machine_updates = payload.get("machine", {})
        person_updates = payload.get("person", {})
        person_id = payload.get("person_id")
        if not isinstance(machine_updates, dict) or not isinstance(person_updates, dict):
            return err("INVALID_EDIT", "machine and person updates must be JSON objects.")
        if person_updates:
            linked = {e["source"] for e in current.edges
                      if e.get("target") == machine_id and e.get("relation") == "ASSOCIATED_WITH"}
            if person_id not in linked:
                return err("INVALID_PERSON", "The selected person is not associated with this machine.", 422)
            if (set(person_updates) & config.SENSITIVE_FIELDS) and not acc().contacts:
                return err("CONTACT_EDIT_FORBIDDEN", "A valid contact access token is required to edit restricted contact fields.", 403)
        try:
            result = update_from_workbook(store.data_dir, current, machine_id, machine_updates,
                                          person_updates, person_id)
            refreshed = store.reload()
            return jsonify(status="ok", update=result, data_version=refreshed.version)
        except (ValueError, KeyError, FileNotFoundError) as exc:
            return err("EDIT_REJECTED", str(exc), 422)
        except Exception as exc:
            app.logger.exception("Infrastructure workbook update failed")
            return err("EDIT_FAILED", f"The workbook update failed: {exc.__class__.__name__}.", 500)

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
        token = os.environ.get("IITM_ACCESS_TOKEN", "")
        supplied = request.headers.get("X-Access-Token", "")
        if not token or not hmac.compare_digest(token.encode(), supplied.encode()):
            return err("FORBIDDEN", "Reload requires the access token (IITM_ACCESS_TOKEN).", 403)
        d = store.reload()
        return jsonify(status="reloaded", data_version=d.version)

    # ---------------------------------------------------------------- static
    @app.get("/legacy/<path:name>")
    def legacy(name):
        return send_from_directory(ROOT / "legacy", name)

    @app.get("/legacy/data/<path:name>")
    def legacy_data(name):
        return send_from_directory(ROOT / "data", name)

    @app.get("/", defaults={"path": ""})
    @app.get("/<path:path>")
    def spa(path):
        if path.startswith("api/"):
            return err("NOT_FOUND", "Unknown API endpoint.", 404)
        if static.exists():
            target = (static / path).resolve()
            if path and target.is_file() and static.resolve() in target.parents:
                return send_from_directory(static, path)
            return send_from_directory(static, "index.html")
        return ("Frontend not built. Run `npm install && npm run build` in ./frontend "
                "(or use the Vite dev server). The API is available under /api.", 200)

    return app
