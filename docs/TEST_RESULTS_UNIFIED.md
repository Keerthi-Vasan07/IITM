# Test results — unified platform

All figures below come from runs performed during delivery on the supplied data (always on **copies** of the data/workbook, never the shipped files). Environment: Linux sandbox, 1 CPU core, Python 3.12, Node 22, headless Chromium 131 with **software** WebGL (SwiftShader); no physical GPU or monitor.

| Suite | Command | Result |
|---|---|---|
| Backend (original 184 + 45 new) | `python -m pytest tests -q` | **229 passed** |
| Frontend UI + geometry | `bash tools/run_ui_tests.sh` | **28 passed** (10 original UI, 6 new UI, 12 geometry) |
| TypeScript | `cd frontend && npm run typecheck` | clean |
| Production build | `npm run build` | succeeds (`frontend/dist` shipped) |
| Real-browser 3D / integration | `cd frontend && npm run e2e` | **25 / 25 passed** |

## What the new tests prove (by requirement)

**Infrastructure** — search by person, machine number, hostname, IP, RAC, PDU, socket, UPS, MCB, DB, department (case-insensitive, partial, exact first); person → all machines in every RAC; RAC/PDU/UPS/DB → machines; duplicate people shown separately and never merged; contact fields hidden/uneditable without token (search, scene, panel, edit API); missing power reported as *partial* with excluded records, never 0; cross-RAC rule (`rac_owners_all`): people selected by RAC-A, totals computed over **all** RACs (mini fixture where a person spans RACs); all 16 ready-made questions and all guided operations execute and validate parameters; saved/history recording; existing 184 engine/oracle/sorting/grouping/relationship/saved-query/contact tests unchanged and passing.

**Editing and data integrity** — edit written to the workbook *and* JSON; exactly the edited cells change; unchanged values are not rewritten; stable IDs across edits, renames and regeneration; regenerating from the workbook reproduces the shipped JSON exactly; backup before every write and restore; invalid IP / negative or non-numeric numbers / bad hostname / empty machine number / unknown PDU / same PDU twice / duplicate machine number rejected without touching data; stale-version 409; removal of an entity requires confirmation and then leaves all other IDs unchanged; edit token and read-only switch; viewing still works when the workbook is missing; saved values immediately visible in search, scene, cables and the query engine.

**3D (real Chromium, WebGL)** — 2 racks / 24 machines / 5 PDUs are drawn from the central data and every object carries its entity ID; PDU mesh is 0.045 × 1.600 × 0.045 m (vertical); 48 cables = exactly the recorded machine→PDU edges, 26 in the open RAC-01; geometry tests show no PDU overlaps a machine or another PDU for every U range and slot; person search → machine list → camera passes through ≥4 distinct intermediate positions, ends aimed at the machine, rack opens, panel opens; navigation to a machine in the other RAC switches the open rack; a second selection mid-flight cancels the first (last wins, camera idle); PDU selection highlights only that PDU, its 13 machines and cables; *Full view* resets; edit → persisted → survives page reload → 3D scene refreshed; changing a PDU assignment creates the new cable; Inventory → View in 3D and 3D panel → Relationships open the same record; no browser console errors.

Machines without a PDU or without a rack position are covered by a backend test on a doctored copy of the data (no cable / listed as “not drawn” with reason); the shipped data contains no such machine.

## Bugs found by the tests and fixed during delivery
* The original 3D project downloads an HDR lighting file from a CDN → crashed WebGL offline. Replaced by procedural lighting.
* Cancelling a camera move left the "busy" flag set and the follow-up stage running; fixed with cancellable flights.
* Selecting a PDU highlighted every PDU used by its machines; now only the selected PDU.
* Cables were too short/thin to see and the opaque rear panel hid PDUs; both changed.

## Not verified
* Visual quality on a real GPU/monitor and at 60 fps – only software-rendered screenshots were inspected.
* Windows start script (`start.bat`) was written but could not be executed in the Linux sandbox. `start.sh` was run from a fresh extract of the final ZIP (venv created, dependencies installed, UI + API served, 229 backend tests passed there).
* Concurrent multi-user editing across several server processes (single-process use is what is supported).
* Excel files edited by Excel itself were not tried other than the supplied workbook.
