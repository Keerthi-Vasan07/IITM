# Integration architecture and mapping

## 1. Source-of-truth decision

`IITM-Infrastructure-Intelligence/dataset_v1.xlsx` remains the editable inventory source. The existing `generate_json_v2.py` remains the only generator for the central entity graph. The 3D SQL database stores only floor-layout metadata and retains its original demo workspace isolated from the real IITM records.

The 3D frontend requests one projection from `/management/api/3d/snapshot`. It receives the central records and relationship edges from the Flask `DataStore`; the browser does not maintain a second inventory copy as an editable database.

## 2. Unified application routing

| URL | Owner | Purpose |
|---|---|---|
| `/` | Vite in development; FastAPI static hosting in production | 3D Digital Twin |
| `/api/*` | FastAPI | Floor zones, RAC floor positions, existing layout APIs |
| `/management/` | Mounted Flask application | Original infrastructure management UI |
| `/management/api/*` | Mounted Flask application | Original deterministic query, search, explorer and analytics APIs plus 3D snapshot/edit APIs |

FastAPI mounts the existing Flask application through WSGI middleware. The original management frontend is built with `/management/` as its asset base so its static assets and API calls stay within the mount.

## 3. Stable object-to-record mapping

The integration deliberately uses the existing internal entity IDs as the 3D object IDs. No mapping is based on display text.

| 3D object | Infrastructure record | Actual examples |
|---|---|---|
| Rack object | `RAC` | `RAC001`, `RAC002` |
| Machine object | `MACHINE` | `MACHINE0001` through `MACHINE0024` |
| Vertical PDU object | `PDU` | `PDU0001` through `PDU0005` |
| Machine owner | `PERSON` | `PERSON0001` through `PERSON0010` |

The labels shown to people are separate fields: for example `MACHINE0001` displays as `M325`, and `RAC001` displays as `RAC-01`.

## 4. Rack positions and visual U size

A machine's RAC is resolved through its recorded `MACHINE -[INSTALLED_IN]-> RAC` edge. Its vertical placement is derived from the `positions` list in the machine record. For example, positions `P40` and `P39` map to a visual span from U39 through U40, because the existing 3D rack model numbers U positions from the bottom.

The visual span is not silently substituted for the recorded `u_size`. If `u_size` is missing, the 3D object is annotated as having an unrecorded U size. If the position list is absent or non-contiguous, the machine is not placed in a guessed location; it remains accessible through search and the management record.

Actual RACs are initially unplaced in the floor layout. The supplied source data has no surveyed room coordinates or verified zones. The existing floor editor is retained for configuring a conceptual layout, and the UI explicitly labels those zones as layout zones. Rack width, depth and height use the original 3D project defaults; they are visual dimensions, not measurements from the workbook.

## 5. PDU and cable mapping

A PDU is associated with a RAC using the recorded `PDU -[INSTALLED_IN]-> RAC` edge. The 3D strip uses the PDU's stable internal ID and display name. The source data does not record total outlet count, outlet geometry or left/right mounting side. The procedural strip is shown on the rack right edge as a visual convention and does not claim a verified mounting side or physical socket count.

Cable connections are generated only from unique `MACHINE -[CONNECTED_TO_PDU]-> PDU` edges. Each valid edge gets one animated dashed curve. A machine with two PDU edges gets two curves; a machine with no PDU edge gets none. The moving dashes are a visual emphasis only, not an electrical-flow simulation.

Other recorded electrical relationships remain in the existing relationship explorer and are not rendered as 3D cables.

## 6. Editing workflow

The 3D details panel submits edits to `/management/api/3d/machines/<machine-id>`. The panel can open the same record in the management explorer; the management explorer also provides **View in 3D**, which returns to the unified 3D app using the stable entity ID. The Flask endpoint:

1. Validates the machine and associated Person ID.
2. Allows only explicitly mapped workbook fields.
3. Locates the original worksheet rows using `source_rows.json`.
4. Writes a temporary workbook copy.
5. Runs the existing JSON generator into a temporary output directory.
6. Stages the regenerated JSON files and replaces the workbook and graph files only after generation succeeds.
7. Reloads the central `DataStore`, clearing cached query results.

Machine fields are updated on the machine's source row. Person fields are updated across all source rows belonging to the same Person entity, preserving the association and avoiding accidental creation of duplicate people. Edits that would collide with another Person record or duplicate a machine number within the same RAC are rejected.

Contact fields continue to require the existing contact access token. An optional `IITM_EDIT_TOKEN` protects edit requests separately.

## 7. UI integration

- **3D Digital Twin:** primary visual workspace, rack layout, universal entity search, machine details and machine-to-PDU connections.
- **Guided Queries:** exposes the existing preset query catalogue through a simpler choose-and-run interface.
- **Infrastructure Management:** embeds the original management UI, preserving the advanced query builder, relationship explorer, analytics, data quality, saved queries and query history.

## 8. Existing 3D source preservation

The original 3D frontend source files replaced during integration are preserved in `3d-twin/legacy/`. The procedural rack/equipment renderer and original FastAPI layout endpoints remain in the active project. The supplied 3D archive did not contain GLB, GLTF or FBX assets.
