# Test results – platform upgrade (run on Windows 11, Python 3.11, Node 23, Chrome 159)

| Suite | Command | Result |
|---|---|---|
| Backend (all, incl. original 229 + 54 new in `tests/test_platform.py`) | `python -m pytest tests -q` | **283 passed** (≈4 min) |
| Frontend type check | `cd frontend && npx tsc --noEmit` | clean |
| Frontend unit + UI (against a live API on a data copy) | `npx vitest run` (needs `API_BASE`/server on :5055, see `tools/run_ui_tests.sh`) | **32 passed** |
| Production build | `npx vite build` | built (Univer editor is a lazily loaded ≈7 MB chunk, 1.9 MB gzip) |
| Real-browser: workbook editor | `npm run e2e:editor` | **8 checks passed** |
| Real-browser: 3D manage panel, floor, export, search, reports | `npm run e2e:platform` | **14 checks passed** |

## What the browser tests prove
* The editor loads the real workbook (RAC-01, RAC-02 tabs), an edit shows *Unsaved changes*, **Save** writes the cell into the
  actual XLSX (verified by re-reading the file through the API), no other cell is lost (1380 → 1380), all 397 merged ranges survive.
* Creating a RAC in the 3D *Manage* panel creates a worksheet, the RAC is listed under *Unplaced RACs* and is **not** placed;
  *Place* enters placement mode; widening the floor by 1 m moves no rack; a machine added through the 3D form appears once in
  the inventory and as a row in the RAC-09 worksheet; deleting it through the dock removes it; the OBJ export returns a ZIP;
  e-mail search shows the person, the matched field and related machines/RACs; query report buttons appear and the PDF is a real PDF.
* No console errors in either run.

## What the backend tests cover (`tests/test_platform.py`)
Workbook load; sheet create/rename/delete(archive)/restore; worksheet→RAC sync and unplaced RACs; machine create/edit/move/delete;
duplicate/overlap/capacity validation; stable-ID preservation (rename, row insert, machine move); workbook↔twin updates;
external change detection incl. own-write suppression and settle time; concurrent edits (409); rollback on failure; dynamic
columns and custom entity types (ROC); e-mail search and privacy masking; single/dual power and shared-upstream analysis;
floor persistence and refusal to shrink over racks; OBJ/MTL/PNG ZIP and watertight STL (re-loaded with trimesh); Excel/PDF
query reports; activity report from audit only; static-asset MIME types (JS, CSS, JSON) and 404 behaviour for missing assets.

## Not tested / caveats (please read)
* **Microsoft Excel itself was not available.** "Edit in Excel" is simulated by writing the file from another process with
  openpyxl (same effect on the file; the watcher, settle-time and lock handling are tested). Excel's file-lock behaviour was
  tested by simulating the permission error, not with a live Excel.
* STL/OBJ files were validated by loading them back with trimesh (watertight, extents, triangle counts), **not** opened in Blender.
* The legacy `frontend/e2e/e2e.mjs` suite uses a Linux Chromium and was not run here.
* Formula-heavy workbooks were exercised with simple formulas (`=A2*2`, `=SUM`) only.
* Not load-tested with very large workbooks (limit 20 000 rows × 400 columns per sheet).

---

## Change: contact restrictions removed (single-administrator application)

Contact fields (e-mail, mobile, alternate contact) are no longer masked, redacted or permission-checked anywhere;
person search by e-mail, mobile and name was added.  Results:

| Suite | Result |
|---|---|
| `python -m pytest tests -q` | **286 passed** (283 before; tests that asserted masking were rewritten to assert visibility, 7 new tests) |
| `npx tsc --noEmit` | clean |
| `npx vitest run` (live API, baseline data) | **32 passed** |
| `npm run e2e:editor` (real Chrome) | **18 checks passed** - grid shows real e-mail, no FIELD_RESTRICTED text, e-mail + mobile edit saved to the XLSX exactly as typed, still shown after reopening, same person ID, searches by e-mail / mobile (3 formats) / name |
| `npm run e2e:platform` (real Chrome) | **all checks passed**, including the person result card and a mobile-number search in the 3D UI |

Notes
* Tests now read a pinned copy of the original workbook and generated data in `tests/fixtures/baseline/`
  (SHA-1 `a9019390…` workbook), not the live `dataset_v1.xlsx`, so they do not change when the application is used.
* The workbook editor previously showed "Loaded" up to 1.2 s before it started tracking edits, so an edit made in that
  window was silently not saved.  The status now appears only once edits are tracked.
* A person is identified by (sheet, name, e-mail).  Editing an e-mail or name on **all** of that person's rows keeps the
  person's ID; editing only one of several rows creates a second person record, because the rows then disagree.
* Not tested: real Microsoft Excel.
