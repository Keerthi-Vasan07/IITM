# Integration of the Infrastructure Management project and the 3D Digital Twin

This document records what was found in the two supplied projects, how they were combined, the decisions
that were taken, and — just as important — what is **not** implemented and why.

## 1. Audit of the two projects

| | Project A — Infrastructure Intelligence | Project B — 3D Digital Twin |
|---|---|---|
| Backend | Flask, in-memory graph over JSON, deterministic query engine | FastAPI + SQLAlchemy + SQLite (`datacenter.db`) |
| Frontend | React 18 + Vite (JSX) | React 18 + Vite (TSX), React-Three-Fiber, drei, GSAP, zustand |
| Data | **Real inventory**: `dataset_v1.xlsx` → `generate_json_v2.py` → `data/*.json` (10 people, 24 machines, 2 RACs, 5 PDUs, 4 sockets, 2 UPS, 3 MCB, 2 DB, 24 power records, graph edges) | **Demo seed data only** (made-up zones A–E, racks and equipment) in its own schema |
| 3D models | – | No model files: every rack / server / PDU is a **procedural** three.js mesh built in `models.tsx`; objects carry no IDs or names |
| Editing | Read-only API | Own CRUD on its demo DB |
| Tests | 184 pytest + 10 vitest | 4 API tests |

Findings that shaped the design:

* B's data cannot be mapped to A's inventory – it is a different, fictional dataset. B's database is therefore **not** used.
* B's "PDU" is a 1U horizontal rack item (`Rack PDU`); there is no strip model. A's data records PDUs per RAC and each machine's connection to up to two PDUs (workbook columns “Connected PDU” and “Connected PDU-2”).
* B fetches its lighting environment (an HDR file) from a CDN at run time. That breaks offline/intranet use and crashed the WebGL context in a sandbox; it was replaced by procedural lighting.
* A's generator creates one Person record **per RAC sheet** (key = RAC + name + e-mail). Consequently *no Person record in the shipped data spans two RACs* – “people with machines across multiple RACs” correctly returns nothing today; the cross-RAC rule is exercised on the mini fixture where such a person exists (`tests/test_unified.py::test_guided_rac_owners_totals_are_across_all_racs_not_just_the_selected_one`).
* `PERSON0004` and `PERSON0005` are both “Prof.Manivannan” with different e-mail values. They are never merged; search and pickers show both with their IDs.
* `ZG-Pdu2` (RAC-01) and `PDU2-ZG` look like two spellings of one PDU. They stay separate records (rule: never auto-merge); both appear in the 3D scene.
* PDU *total* sockets are not recorded; “used sockets” is only a link count. Machine U size is derived from the “U model” text and is missing for M1035 (it has four recorded positions).
* Rack **zones and floor coordinates are not recorded**. They are not inferred (rule 11).

## 2. Architecture

```
Excel workbook  ──(generate_json_v2.py, unchanged)──►  data/*.json  ──►  Dataset (graph, indexed, cached by version)
   ▲  ▲                                                                       │
   │  └── backup + atomic install ◄── WorkbookService transaction ◄── editing.py (validation)   │
   │                                                                           ▼
   └─ edited in Excel → "Regenerate"                  Flask API: query engine · guided · explorer · twin (scene, search, detail)
                                                                              │
                                  React app: Overview · 3D Twin · Ask · Inventory · Explorer · Analytics · Quality · Advanced · Saved · Data · Settings
```

* **One backend, one dataset.** B's frontend was ported into the A frontend as `frontend/src/twin/` (TypeScript, lazy-loaded so the heavy 3D bundle is only downloaded on first visit and then stays mounted so the scene is never reloaded when navigating).
* B's original project is preserved untouched in `legacy/3d_project_original/`.
* The only new data file is `data/id_registry.json` (stable IDs, see §3). All supplied data is preserved.

## 3. Source of truth, persistence and stable IDs

* **The Excel workbook is the editable source of truth; JSON is generated.** Every edit made in the application is applied to the workbook and the JSON is regenerated with the project's own generator, so a later manual regeneration can never lose an edit.
* One edit = one transaction (`backend/workbook.py`): lock (thread + lock file) → optimistic version check (409 on a stale record) → modify a copy of the workbook → generate into a temp folder → apply the ID registry → reject if relationships would be invalid → **refuse to silently drop an entity** (409 `WOULD_REMOVE_ENTITIES`, confirm to proceed) → timestamped backup (workbook + JSON, last 50 kept) → atomic install → reload.
* Only cells whose value actually changed are written; merged cells are written through their anchor cell. A test proves exactly the edited cells differ.
* openpyxl re-saves empty-string cells as truly empty cells and integer-valued numbers as integers (`"750.0"` → `750`). Both are identical for the generator and the engine; the workbook was verified to regenerate byte-identical JSON before and after a round trip except for that numeric spelling.
* **Stable IDs** (`backend/idregistry.py`): `natural key → ID` registry. IDs are never reused or renumbered when something is added; renaming a person or changing a machine number keeps the ID (the app re-keys the registry first). Edge IDs are not stable (nothing references them).
* **Not editable in the app (by design):** RAC assignment and rack positions (they are the *rows* of the workbook – moving a machine means moving rows), creation of new people/machines/PDUs/sockets. These stay Excel tasks (Data management page). The panel shows them read-only with an explanation. Assigning a PDU/socket is limited to those that exist.
* Editing authorisation: `IITM_EDIT_TOKEN` (optional but recommended off-localhost), `IITM_READ_ONLY=1`. Contact fields have no additional restriction. `run.py` warns when serving on a non-local address without a token.

## 4. 3D object ↔ inventory mapping

B's models are procedural, so each 3D object is created *from* a record and carries its entity ID: `rack:RAC001`, `machine:MACHINE0001`, `pdu:PDU0001`, `cable:MACHINE0001>PDU0001` (`userData.entityId`). `GET /api/twin/mapping` lists every object with entity ID and display identifier and reports entities that have no 3D object (a machine without a rack position, a PDU in no RAC) with the reason – they are never given an invented position, and still open in the panel/search. If imported GLB assets are added later, their node names must be the entity IDs.

Visual constants that are **not inventory data**: rack footprint 0.6 × 1.0 m, 1U = 44.45 mm, room 20 × 15 m, rack floor positions (`storage/layout.json`, editable in *Edit floor layout*; default is a row).

## 5. Vertical PDU and machine→PDU cables

* PDUs are 45 × 45 mm × 1.6 m strips on the rear vertical rails, alternating left/right and stacked in depth (up to 6 per rack; more would be reported, not overlapped). Geometry tests prove no strip overlaps any machine position or another strip.
* The strip's outlet modules are decorative; the dataset does not record socket counts, so no socket numbers are drawn. A coloured plug marker appears at each *recorded* connection.
* **One cable per recorded machine→PDU relationship** (48 in the data, de-duplicated). Blue = the machine's first PDU column, orange = the second (order read from the workbook columns, see `backend/connections.py`). Cables “plug in” (grow) when they first appear or when the assignment changes; on a selected machine/PDU a marker travels along the highlighted cables. This is a visual aid, not an electrical simulation. No cables exist for PDU→socket→UPS→MCB→DB; those remain in the explorer.
* Machines with no PDU or no position get no cable; the rest are unaffected.

## 6. Search, navigation, cameras

* `GET /api/twin/search` indexes every identifier field of every entity type (+ department), ranks id/exact → normalised → prefix → substring, shows the type and a disambiguating subtitle, flags duplicate names, never picks silently when several equally good matches exist, and includes contact fields (e-mail, mobile) with phone/e-mail normalisation.
* Associated machines: Person → all machines in every RAC; RAC → installed machines + capacity; PDU → connected machines (only that PDU highlighted); Socket/UPS/MCB/DB → machines reached through the recorded chain; Department → machines of its people; Machine → itself.
* Camera: GSAP, interruptible; crossing the room rises above rack height, approach points avoid other racks' footprints, rack first then machine, rack door opens on arrival, user input cancels the move, a later selection supersedes an earlier one, *Full view* resets.
* Management ↔ 3D uses real entity IDs only (`frontend/src/nav.js`): “View in 3D” in Inventory, Explorer and query results; “Open relationships” in the 3D panel.

## 7. Simplified management

* *Ask a question*: 16 ready-made questions and a guided builder (entity → what you want → choose record(s) → Run). `backend/guided.py` turns each into an ordinary query spec for the **same engine**, so scope, included/excluded records and evidence are identical; “Refine in Advanced query” opens the generated spec.
* The full 8-step builder is unchanged under **Advanced query**, with saved queries and history. Explorer, Analytics (already covered all requested dashboards), Data quality, contact protection are unchanged.

## 8. What was not done / limits

* Real GPU rendering was not available in the build sandbox; all 3D verification ran in headless Chromium with software WebGL (see TEST_RESULTS_UNIFIED.md). Visual polish on a real GPU/monitor has not been reviewed by a person.
* B's equipment catalogue / drag-to-install and its zones (A–E) were retired: they create fictitious machines in a separate DB and contradict “do not invent data”. B's rack **placement** (pick up, rotate, drop, remove from floor) is kept as *Edit floor layout*, persisted to `storage/layout.json`.
* No model GLBs exist, so none are redistributed.
* RAC / rack-position edits and creation of new entities are Excel-only (see §3).
* The built-in Flask server is single-process; use `gunicorn -w 1 --threads 8 'backend.app:create_app()'` (workers share one lock file but each worker caches its own data view).
