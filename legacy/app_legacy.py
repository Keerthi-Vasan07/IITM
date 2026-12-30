from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import xml.etree.ElementTree as ET

from flask import Flask, jsonify, request, send_from_directory

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
HTML_FILE = BASE_DIR / "output_all_values_search.html"
GENERATOR = BASE_DIR / "generate_json_v2.py"
WORKBOOK_FILE = BASE_DIR / "dataset_v2.xml"

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024
generation_lock = threading.Lock()


REQUIRED_JSON_FILES = [
    "person.json", "machine.json", "rac.json", "pdu.json", "mcb.json",
    "ups.json", "power.json", "socket.json", "db.json", "edges.json",
]


def run_generator_staged(workbook_path: Path):
    """
    Run generate_json.py into a temporary staging directory, validate all
    generated JSON files, and atomically replace files in DATA_DIR only on
    success so previous valid JSON output is never corrupted on failure.
    """
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="data_stage_", dir=str(BASE_DIR)) as tmp_dir:
        stage_dir = Path(tmp_dir)
        result = subprocess.run(
            [sys.executable, str(GENERATOR), str(workbook_path),
             "--output", str(stage_dir)],
            cwd=BASE_DIR, capture_output=True, text=True, timeout=180
        )
        if result.returncode != 0:
            return False, {
                "status": "error",
                "message": "generate_json.py returned an error.",
                "stdout": result.stdout[-12000:],
                "stderr": result.stderr[-12000:],
            }, 500

        # Validate all required JSON files in staging before replacing DATA_DIR
        for fname in REQUIRED_JSON_FILES:
            fpath = stage_dir / fname
            if not fpath.exists():
                return False, {
                    "status": "error",
                    "message": f"Missing generated file: {fname}",
                }, 500
            try:
                parsed = json.loads(fpath.read_text(encoding="utf-8"))
                if not isinstance(parsed, list):
                    raise ValueError(f"{fname} is not a JSON array")
            except (json.JSONDecodeError, ValueError) as exc:
                return False, {
                    "status": "error",
                    "message": f"Invalid JSON in {fname}: {exc}",
                }, 500

        report = {}
        report_path = stage_dir / "validation_report.json"
        if report_path.exists():
            try:
                report = json.loads(report_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                return False, {
                    "status": "error",
                    "message": f"Invalid validation_report.json: {exc}",
                }, 500
            if report.get("duplicate_ids") or report.get("edge_errors"):
                return False, {
                    "status": "error",
                    "message": "Graph validation failed; previous JSON preserved.",
                    "validation": report,
                }, 500

        # All checks passed: replace files in DATA_DIR
        for fpath in stage_dir.iterdir():
            if fpath.is_file() and fpath.suffix == ".json":
                os.replace(fpath, DATA_DIR / fpath.name)

        return True, {
            "status": "success",
            "message": "Workbook saved and JSON files regenerated.",
            "validation": report,
            "stdout": result.stdout[-5000:],
        }, 200


def ensure_initial_json():
    """Generate initial JSON files on startup if missing or outdated."""
    fallback = BASE_DIR / "infrastructure_data.xls"
    source = WORKBOOK_FILE if WORKBOOK_FILE.exists() else (fallback if fallback.exists() else None)
    if not source or not GENERATOR.exists():
        return
    missing = any(not (DATA_DIR / f).exists() for f in REQUIRED_JSON_FILES)
    outdated = (not missing) and any(
        (DATA_DIR / f).stat().st_mtime < source.stat().st_mtime
        for f in REQUIRED_JSON_FILES
    )
    if missing or outdated:
        with generation_lock:
            ok, info, _ = run_generator_staged(source)
            if ok:
                print("[STARTUP] Initial JSON files generated from", source.name)
            else:
                print("[STARTUP WARNING] Initial JSON generation failed:", info.get("message"))


@app.get("/")
def home():
    if not HTML_FILE.exists():
        return "index.html was not found. Put index.html beside app.py.", 404
    return send_from_directory(BASE_DIR, "index.html")


@app.get("/api/health")
def health():
    return jsonify({
        "status": "ok",
        "generator_exists": GENERATOR.exists(),
        "workbook_exists": WORKBOOK_FILE.exists(),
    })


@app.get("/api/workbook")
def get_workbook():
    """Return the latest saved SpreadsheetML workbook for refresh persistence."""
    fallback = BASE_DIR / "infrastructure_data.xls"
    target = WORKBOOK_FILE if WORKBOOK_FILE.exists() else (fallback if fallback.exists() else None)
    if not target:
        return jsonify({"status": "error", "message": "No workbook found."}), 404
    return target.read_text(encoding="utf-8"), 200, {"Content-Type": "application/xml; charset=utf-8"}


@app.post("/api/update")
def update_json():
    """Save the editor's current workbook and regenerate all JSON files."""
    if not GENERATOR.exists():
        return jsonify({"status": "error", "message":
                        "generate_json.py was not found beside app.py."}), 500

    payload = request.get_json(silent=True) or {}
    revision = payload.get("revision")
    workbook_xml = payload.get("workbook_xml")
    if not isinstance(workbook_xml, str) or not workbook_xml.strip():
        return jsonify({"status": "error", "message":
                        "Missing workbook_xml in request."}), 400

    if len(workbook_xml.encode("utf-8")) > 20 * 1024 * 1024:
        return jsonify({"status": "error", "message":
                        "Workbook is too large (maximum 20 MB)."}), 413

    try:
        ET.fromstring(workbook_xml)
    except ET.ParseError as exc:
        return jsonify({"status": "error", "message":
                        f"Invalid workbook XML: {exc}"}), 400

    with generation_lock:
        temp_file = WORKBOOK_FILE.with_suffix(".xml.tmp")
        try:
            temp_file.write_text(workbook_xml, encoding="utf-8")
            os.replace(temp_file, WORKBOOK_FILE)

            ok, payload_out, code = run_generator_staged(WORKBOOK_FILE)
            payload_out["revision"] = revision
            return jsonify(payload_out), code
        except subprocess.TimeoutExpired:
            return jsonify({"status": "error", "message":
                            "JSON generation timed out after 180 seconds.",
                            "revision": revision}), 504
        except Exception as exc:
            return jsonify({"status": "error", "message": str(exc),
                            "revision": revision}), 500
        finally:
            if temp_file.exists():
                temp_file.unlink(missing_ok=True)


if __name__ == "__main__":
    if not GENERATOR.exists():
        raise SystemExit("Missing generate_json.py. Keep it beside app.py.")
    if not HTML_FILE.exists():
        raise SystemExit("Missing index.html. Keep it beside app.py.")
    ensure_initial_json()
    print("IITM Infrastructure Master Sheet")
    print("Open http://127.0.0.1:5000")
    print("JSON output folder:", DATA_DIR)
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
