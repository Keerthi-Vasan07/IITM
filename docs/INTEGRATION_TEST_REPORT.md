# Integration validation report

Date: 20 December 2026

## Completed checks

| Check | Result | Evidence |
|---|---|---|
| ZIP extraction and source audit | Passed | Both archives extracted; folder structures, source files, docs, data and tests inspected |
| Infrastructure entity inventory | Passed | 10 people, 24 machines, 2 RACs, 5 PDUs, 4 sockets, 2 UPS, 3 MCB, 2 DB, 24 power records, 142 edges |
| Excel generator reproduction | Passed | Re-generated all 12 shipped JSON outputs from `dataset_v1.xlsx`; each output matched the supplied JSON byte-for-byte |
| Python syntax compilation | Passed | `py_compile` completed for modified Flask integration modules and 3D FastAPI backend |
| Existing 3D backend tests | Passed | 6 tests passed, including a new check that actual RAC001/RAC002 are seeded unplaced and demo rows remain isolated |
| Workbook edit helper tests | Passed | Added two pytest tests; machine hostname, Person department and both PDU edges round-tripped through a temporary workbook, and a Person edit that would merge records was rejected |

## Checks not completed in this environment

| Check | Status | Reason |
|---|---|---|
| Infrastructure Flask API pytest suite | Not run to completion | Flask is not installed in the execution environment; package installation failed because outbound package registry access was unavailable. The two new workbook-writeback tests passed independently (2 passed). |
| 3D frontend TypeScript/Vite production build | Not completed | npm dependencies were not installed; `npm ci --offline` failed because required packages were not in the local npm cache |
| Full unified FastAPI + mounted Flask runtime | Not completed | Depends on Flask being installed and the frontend dependency/build steps being available |
| Browser-level 3D visual inspection | Not completed | No browser runtime or installed frontend dependencies were available in this execution environment |
| Full 3D edit round-trip through HTTP endpoint | Partially checked | The workbook update/generation helper was smoke-tested directly; the Flask HTTP endpoint could not be run without Flask |

## Important data/layout caveats

- No verified physical room coordinates were supplied. Actual RACs are seeded as unplaced and must be positioned in the conceptual floor editor before camera navigation to them can work.
- One machine has no recorded `u_size`; its visual span is derived only from its recorded position labels and is labelled as unrecorded.
- PDU total outlet counts are absent; no outlet count is asserted by the 3D PDU model.
- The 3D archive contains procedural geometry, not imported GLB/GLTF/FBX assets.

## Deployment gate

Do not treat this ZIP as production-verified until the infrastructure tests, frontend builds, full unified runtime, contact restrictions, workbook edit round-trip and browser navigation scenarios are run in an environment with dependencies installed. The source and setup scripts are included so those checks can be completed locally.
