# Platform guide: workbook editor, synchronisation, RAC/machine management, 3D export, reports

This document describes what was added on top of the unified project. Everything works on **one dataset**: the real
`dataset_v1.xlsx`. JSON in `data/` is derived from it by `generate_json_v2.py` and is never edited by hand.

## 1. Architecture

```
 Excel (desktop) ──┐                                   ┌── React pages (inventory, search, query, explorer…)
 Browser editor ───┤  dataset_v1.xlsx ── WorkbookService ── generate_json_v2.py ── data/*.json ── DataStore ──┤
 3D Digital Twin ──┘   (single source)   (lock · revision · backup · atomic install)                     └── 3D Digital Twin
                                         │
                                         ├── data/id_registry.json   stable IDs (RAC, MACHINE, PERSON, POWER, custom types)
                                         ├── storage/layout.json     floor + rack positions (presentation only)
                                         ├── storage/audit.jsonl     every recorded change (the only source for activity reports)
                                         ├── storage/sync_state.json hash of the last workbook state the app wrote/loaded
                                         └── storage/backups, storage/archive
```

* Every write goes through `WorkbookService.apply` (`backend/workbook.py`): process lock + lock file → optimistic revision
  check → backup → mutate a copy with openpyxl → validate → regenerate JSON in a temp dir → atomic install
  (workbook, registry, JSON) → audit + event. A failure at any step leaves the previous state in place.
* `Revision` = first 16 hex characters of the workbook file's SHA-1.
* Server-Sent Events (`GET /api/events`) tell open pages when data or layout changed; pages refresh in place.

## 2. Browser workbook editor (Excel / data management → *Workbook editor*)

* Engine: **Univer** (Apache-2.0 presets: sheets-core, filter, find-replace). Univer's own XLSX import/export is a paid
  feature, so it is **not** used: the server reads/writes the real XLSX with openpyxl and converts to a compact grid format
  (`backend/sheets.py`; client side `frontend/src/components/univerWire.js`).
* Features: all worksheets as tabs, cell editing, formula bar, formulas, copy/paste, insert/delete rows and columns,
  column/row resizing, basic formatting, filter, find/replace, add / rename / delete worksheet, unsaved-change marker,
  Save, Reload, conflict and error banners, automatic refresh when the file changes elsewhere.
* Saving only writes cells whose value, formula or style really changed; untouched cells keep their exact type, theme
  colours and number formats. Row/column insert/delete are replayed on the real sheet (openpyxl shifts styles; merges and
  sizes are shifted by the server). Required headers (`MACHINE NUMBER`, `Position`) must remain.
* Formulas are written as formulas. openpyxl cannot store cached results, so values computed by the browser are kept in
  `storage/formula_values.json` for the JSON generator; Excel recalculates when the file is opened.
* Worksheet = RAC. *Add RAC worksheet* creates a template sheet (headers, position rows P1…Pn, Total U); the RAC appears
  under **Unplaced RACs** in the 3D twin and is never placed automatically. Renaming keeps the RAC identity. Deleting
  **archives** (see §6).
* Every column - including e-mail and mobile - is shown and saved exactly as stored in the workbook (single administrator: no masking, no field-level permissions).

## 3. Stable identity

| Entity | Key used to keep the ID | Survives |
|---|---|---|
| RAC | explicit sheet→RAC table in `id_registry.json` (`racs`) | rename, reorder; archived RACs keep their ID, IDs are never reused |
| Machine | machine number (and sheet) | row moves, U moves, moves between sheets (`reconcile`) |
| Person / Power / custom types | natural keys | sheet rename (re-keyed) |

`Registry.reconcile` also repairs *external* edits: a sheet renamed in Excel (≥50 % machine-number overlap) keeps its RAC;
a machine moved to another sheet keeps its ID. Each repair is written to the audit log (`sync.reconcile`).
Row numbers are never identifiers. New IDs use `RAC0003`, `MACHINE0025`, … (existing short IDs are kept).

## 4. Synchronisation

* **Workbook → twin.** `SyncWatcher` (`backend/sync.py`) compares the workbook hash with `known_hash` every
  `IITM_WATCH_INTERVAL` seconds; a changed hash must stay stable for one more check (settle time) and be a readable
  workbook before it is loaded. Then: validate → regenerate JSON → reconcile IDs → publish `data_changed`.
* **Twin → workbook.** Machine edits, create/move/delete machine, RAC create/rename/resize/archive all call the same
  service. Floor and rack *positions* are presentation data and live in `storage/layout.json` (the workbook has no
  coordinates).
* **Loop prevention.** After every write the new hash is stored in `known_hash` (and `storage/sync_state.json`), so the
  watcher recognises the app's own writes and ignores them.
* **Conflicts.** Every write may carry `expected_revision`/`base_revision`; if the file changed meanwhile the API returns
  `409 REVISION_CONFLICT` and nothing is written. The editor offers *Reload latest*.
* **Excel has the file open.** Replacing the file fails with `423 WORKBOOK_LOCKED`; the change is not lost and nothing is
  half-written. `GET /api/sync/status` reports `open_in_excel`.
* **Invalid external edit.** The previous JSON stays live, a `sync_error` event and audit record are produced.

## 5. RAC, machine and entity management

* Validation: capacity (`Total U`), machine U size, overlap, duplicate machine numbers, unknown PDU/socket, same PDU twice,
  invalid RAC. Errors are returned as `422 VALIDATION` with per-field `issues`.
* Rack position on the floor: *Manage → Unplaced RACs → Place*, then click the floor (R rotates, Esc cancels).
* Other entities (persons, departments, PDU, MCB, UPS, DB, custom types such as ROC): `POST/PUT/DELETE /api/infra/<type>`.
* Power: `power.mode` is `none | single | dual | multi`. `redundancy.status` is `independent`, `shared_upstream`
  (both PDUs trace back to the same MCB/DB/UPS) or `unknown`; **two PDUs are never assumed to mean independent power**.
  The 3D cables keep their original animation; selecting a machine shows its PDUs and upstream path.

## 6. Delete policy (never silent)

* Deleting a worksheet/RAC requires confirmation, saves the sheet to `storage/archive/<ts>_<sheet>.xlsx` + `.json`
  manifest, takes a backup, retires the RAC in the registry, keeps the layout entry. **Restore** (Data management →
  Archives, or `POST /api/workbook/archives/<id>/restore`) brings back sheet, RAC ID and 3D position.
* Deleting a machine requires `confirm=1`; the row span is cleared (backup first).

## 7. Dynamic metadata and extensibility

* Any workbook column that is not a known field becomes an **attribute** (`data/attributes.json`): snake_case key, label =
  original header, sensitivity inferred from names such as mail/mobile/phone. Attributes are stored, shown in the machine
  panel, searchable, usable as query filters/columns and editable (with the same validation).
* New entity types: add rows to a `_Catalog` sheet (`ENTITY, NAME, RAC, LINKS` + attribute columns). Built-in types
  (PDU, SOCKET, UPS, MCB, DB) and custom types (e.g. `ROC`) are declared there; relationships come from `LINKS`.
  Sheets whose name starts with `_` are not RACs. `entity_types.json` is generated.
* `GET /api/metadata` returns entity definitions (fields, labels, types, required, searchable, editable);
  `PUT /api/metadata/overrides` (edit token) stores administrator overrides in `storage/metadata_overrides.json`
  (label, required, searchable, editable, pattern, min, max) — enforced by the editing validators.
* Saved queries refer to fields by name, so adding attributes never breaks them.

## 8. Search

`GET /api/twin/search?q=` (and the universal search in the 3D twin) indexes every populated field of every entity,
including dynamic ones. Each result shows the **matched field and value**, and `related` machines, RACs and department.
Searching an e-mail address or a mobile number finds the person and returns their profile (`person`: name, department,
e-mail, mobile, alternate contact, machines with RAC / position / PDUs, RACs). E-mails ignore case, `mailto:` and stray spaces,
and an address inside a multi-address cell matches on its own; phone numbers match on their last 10 digits, so
`+91 98765-43210`, `98765 43210` and `9876543210` are equivalent (the stored value is never rewritten). Names shared by several
people return each person separately. Relationships come from the graph (Person -> Machine -> RAC / PDU), not text matching.
Numeric fields match exactly only (so `5` does not match every `15`). Contact fields are searchable and displayed like any other.
Editing an e-mail or name in the sheet keeps the person's ID when the match is unambiguous (same sheet and name / e-mail).

## 9. Floor

`GET/PUT /api/twin/floor`: width, length (3–200 m), grid visibility, spacing (0.1–5 m), floor/grid colours, floor edge.
Stored in `storage/layout.json` (survives restart). **No rack is ever moved**; shrinking the floor so that a placed rack
would fall outside is refused with the offending RAC names.

## 10. 3D export (`GET /api/twin/export`)

| Parameter | Values |
|---|---|
| `format` | `obj` (ZIP: model.obj + model.mtl + floor_grid.png + README), `stl` (binary) |
| `scope` | `arena`, `rac` (+`racs=ID`), `selection` (+`racs=ID,ID`) |
| `unit`, `scale` | `m` `cm` `mm` `in`; scale multiplier (0.1 = 1:10). OBJ default m (Y-up). STL default mm (Z-up) |
| `cables`, `machines`, `pdus`, `floor` | include flags |
| `split=1` | STL: one file per RAC in a ZIP |

Geometry is real triangle meshes built with the same dimensions as the 3D view. STL parts are fused with a boolean union,
given small mounting tabs and checked watertight with trimesh; warnings (print-bed size, thin parts, unplaced RACs, any
non-watertight result) are returned in the `X-Export-Warnings` header and shown in the UI.

## 11. Reports

* `POST /api/query/report` `{spec, format: "xlsx"|"pdf", name}`: runs the saved query engine, pages through *all* rows
  (up to 20 000) and writes: title, generated time, query name, starting entity, filters, relationships, calculations,
  grouping, columns, sorting/limits, results, totals (xlsx uses live `=SUM`), and the raw query JSON for reproduction.
  Contact columns are included as recorded.
* `GET /api/reports/activity?format=xlsx|pdf&since=&until=&action=&source=` is built **only from `storage/audit.jsonl`**.
  History that was not recorded is not reconstructed, and the report says so.

## 12. Backups and recovery

| What | Where | Restore |
|---|---|---|
| Before every write | `storage/backups/<id>/` (workbook + JSON + registry, last 50) | Data management → Backups → Restore (current state is backed up first) |
| Deleted RAC worksheets | `storage/archive/` | Data management → Archived RAC worksheets → Restore |
| Original files before this upgrade | the `IITM-Unified-baseline-backup` copy next to the project (if you made it) | copy back |
| Corrupt/invalid workbook on startup or sync | previous JSON stays live; error shown in the status bar and audit | fix the file, or restore a backup |

Manual recovery: stop the server, copy `dataset_v1.xlsx` and `data/` from a backup folder, start again.

## 13. API summary (new or extended)

| Method & path | Purpose |
|---|---|
| `GET /api/workbook`, `GET /api/workbook/sheet/<name>` | sheet list + revision; one sheet (real cell values) |
| `POST /api/workbook/save` | save changed sheets (`base_revision` → 409 on conflict) |
| `POST/PUT/DELETE /api/workbook/sheets[/<name>]` | create / rename / archive worksheet-RAC |
| `GET /api/workbook/archives`, `POST …/<id>/restore` | archived RACs |
| `GET /api/events` | Server-Sent Events (`data_changed`, `layout_changed`, `sync_started`, `sync_error`) |
| `GET /api/sync/status`, `POST /api/sync/check` | revision, in-sync flag, Excel-open flag; check now |
| `GET /api/audit`, `GET /api/reports/activity` | recorded events; activity report |
| `GET/POST/PATCH/DELETE /api/racs[/<id>]` | RAC management (Digital Twin) |
| `POST /api/machines`, `DELETE /api/machines/<id>`, `POST /api/machines/<id>/move` | machine create/delete/move |
| `POST /api/machines/<id>/persons`, `DELETE /api/persons/<id>`, `PUT /api/departments` | owners and departments |
| `POST/PUT/DELETE /api/infra/<type>[/<id>]` | PDU, MCB, UPS, DB, SOCKET and custom types |
| `GET /api/metadata`, `PUT /api/metadata/overrides` | entity/attribute definitions and overrides |
| `GET/PUT /api/twin/floor`, `GET /api/twin/export` | floor and export |
| `POST /api/query/report` | Excel / PDF query report |
| `PUT /api/twin/machine/<id>` | (existing) machine edit — now writes with revision, audit and events |

All edit endpoints require the edit token when `IITM_EDIT_TOKEN` is set (`X-Edit-Token`), honour `IITM_READ_ONLY`, validate
input server-side and never return filesystem paths. Error body: `{status:"error", code, message, issues?}`.

## 14. Limitations

* openpyxl preserves values, formulas, styles, merges, sizes, but **drops images, charts, pivot tables and macros** in the
  workbook. The shipped workbook contains none; back up before adding such objects.
* The grid shows formula results computed by the browser's formula engine; functions it does not implement may show an
  error in the editor (this was not exhaustively tested; the formula text is kept in the workbook).
* Rename/move detection of *external* edits is heuristic (≥50 % overlap / same machine number); ambiguous cases create new
  IDs and are listed in the audit log.
* One machine per rack-unit span and one owner row set per machine, as in the existing workbook layout.
* All sheets are loaded into the editor at once (max 20 000 rows × 400 columns per sheet).
* If Excel keeps the workbook open, browser saves fail with `WORKBOOK_LOCKED` until Excel closes it.
* The legacy `npm run e2e` suite uses `@sparticuz/chromium` (Linux). On Windows use `npm run e2e:editor` and
  `npm run e2e:platform` (system Chrome/Edge).
