# IITM Infrastructure Intelligence + 3D Digital Twin

One application that combines

* the **Infrastructure Intelligence** platform (inventory data from Excel, deterministic query engine, relationship explorer, analytics, data quality) and
* the **3D Digital Twin** (interactive racks and machines, vertical PDUs, animated machine→PDU cables, universal search, cinematic navigation, editable machine panel),

on **one dataset**. The Excel workbook stays the editable source of truth; JSON is generated from it.
Read [`docs/INTEGRATION.md`](docs/INTEGRATION.md) for what was found in the two source projects, the design decisions and the known limits.

## Quick start (Python 3.10+; the UI is pre-built, Node is not needed to run)

**Windows**
```bat
start.bat
```
**Linux / macOS**
```bash
./start.sh
```
Both create `.venv`, install `requirements.txt` on first run, then serve **http://127.0.0.1:5000**.
Manual equivalent: `python -m venv .venv`, activate it, `pip install -r requirements.txt`, `python run.py`
(`--host 0.0.0.0 --port 8080` to change the address).

Configuration: copy `.env.example` to `.env` (loaded by `start.sh` / `start.bat`). Important variables:

| Variable | Meaning |
|---|---|
| `IITM_EDIT_TOKEN` | Token required (header `X-Edit-Token`, set in **Settings**) for every edit. Strongly recommended when the server is not bound to localhost. |
| `IITM_READ_ONLY=1` | Disable all edits, regeneration and restore. |
| `IITM_WORKBOOK`, `IITM_DATA_DIR`, `IITM_STORAGE_DIR` | Locations (defaults `./dataset_v1.xlsx`, `./data`, `./storage`). |

For more than one user run a single-process WSGI server: `pip install gunicorn && gunicorn -w 1 --threads 8 'backend.app:create_app()'`.

## What you can do

| Screen | Purpose |
|---|---|
| **3D Digital Twin** | Search anything (person, machine no., hostname, IP, RAC, PDU, socket, UPS, MCB, DB, department) → associated machines → pick one → the camera travels to its RAC and the machine, the rack opens, the **Person / Machine / Power** panel appears and can be edited (Edit → Save/Cancel). Vertical PDUs and one animated cable per recorded machine→PDU connection (blue = PDU column 1, orange = column 2). *Full view*, *Top*, *Isometric*, *Rear view (PDUs)*, cables on/off, *Edit floor layout* (pick up / rotate / drop racks). |
| **Ask a question** | 16 ready-made questions and a guided builder: choose an entity → what you want to know → record(s) → Run. Same engine, same audit trail; *Refine in Advanced query*. |
| **Inventory** | Sortable, filterable tables for machines, people, RACs, PDUs, UPS, MCB, DB, sockets with *View in 3D*, *Details / edit*, *Relationships*. |
| **Relationship explorer / Analytics / Data quality / Saved and history** | Existing features, unchanged (Overview now also summarises data-quality findings). |
| **Advanced query** | The full 8-step builder: AND/OR/NOT, nested filters, relationship traversal, aggregations, grouping, ranking, comparison, calculation scope, saved queries, history. |
| **Excel / data management** | **Browser workbook editor** on the real `dataset_v1.xlsx` (tabs, formulas, formatting, add/rename/delete worksheet = RAC, save with conflict detection), workbook info and download, *Regenerate*, backups and restore, archived RACs, recorded activity and activity report. |
| **Settings** | Optional edit token (kept in the browser tab only). There are no field-level restrictions: mobile numbers and e-mail addresses are always visible, searchable and editable. |

### New in this version
Browser Excel editor · two-way workbook ⇄ twin synchronisation with external-Excel detection · stable RAC/machine IDs · unplaced RACs ·
RAC/machine/entity CRUD with validation · single/dual-source power with redundancy analysis · customisable floor · OBJ/STL export ·
email/any-attribute search · dynamic columns and entity types (e.g. ROC) · query reports (Excel/PDF) and activity reports.
See **[docs/PLATFORM.md](docs/PLATFORM.md)** (architecture, API, sync, backup/recovery, reports/exports, limitations).

### How edits are stored
Edits go into `dataset_v1.xlsx` (only the changed cells), the JSON is regenerated with the project's own `generate_json_v2.py`, internal IDs stay stable (`data/id_registry.json`), and a timestamped backup of workbook + JSON is written first (`storage/backups`). If you edit the workbook in Excel yourself and save it, the running server notices the change within a couple of seconds, validates and regenerates the data, and every open page refreshes (set `IITM_WATCH=0` to turn this off and use **Regenerate** instead). Close Excel (or at least save) before saving in the browser, otherwise the browser save reports `WORKBOOK_LOCKED`.

## Layout
```
backend/            Flask API, engine, guided.py, twin.py, editing.py, workbook.py, idregistry.py, connections.py
frontend/src/       App shell and management pages;  twin/ = 3D (TypeScript, React-Three-Fiber)
frontend/dist/      production build (served by Flask)
frontend/e2e/       real-browser tests for the 3D scene
data/  dataset_v1.xlsx  generate_json_v2.py   your supplied data and generator (data/id_registry.json is the only addition)
storage/            saved queries, history, 3D floor layout, backups
tests/  tools/      pytest suites, UI test runner, run_all_tests.sh
docs/               INTEGRATION.md, TEST_RESULTS_UNIFIED.md and the original project docs
legacy/             original project A legacy files; legacy/3d_project_original = project B as supplied
```

## Tests
```bash
python -m pytest tests -q                 # backend: engine, data oracle, editing, 3D scene, search, guided
bash tools/run_ui_tests.sh                # React UI tests against a live API on a COPY of the data
cd frontend && npm install && npm run build && npm run e2e   # (Linux) headless-Chromium tests of the 3D scene
cd frontend && npm run e2e:editor && npm run e2e:platform   # Windows/any: system Chrome or Edge (set CHROME=path if needed)
bash tools/run_all_tests.sh               # everything (E2E=1 to include the browser tests)
```
Results: [`docs/TEST_RESULTS_UNIFIED.md`](docs/TEST_RESULTS_UNIFIED.md).

## Frontend development
`cd frontend && npm install && npm run dev` (proxy to Flask on :5000) · `npm run typecheck` · `npm run build`.
The original project A documentation is kept in `docs/README_PROJECT_A_ORIGINAL.md` and the other `docs/*.md` files.
