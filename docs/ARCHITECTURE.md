# IITM Infrastructure Intelligence — Architecture

## Independent Database Architecture

The application runs **independently of Excel**. `dataset_v1.xlsx` is only an optional reference/import source.

- **Primary Database**: SQLite (`storage/iitm.db`, configurable via `IITM_DB_PATH`) with WAL mode enabled.
- **Tables**: `entities`, `edges`, `entity_types`, `attribute_defs`, `floor_config`, `zones`, `rack_layouts`, `audit_events`, `saved_queries`, `query_history`, `app_meta`.
- **Snapshot Sync**: Every SQLite write atomically refreshes `data/*.json` so the indexed in-memory graph engine (`backend/store.py` + `backend/dataset.py`) delivers fast queries, relationship traversal, analytics, and reports.
- **Single-Administrator Mode**: Full read/write/search access to all fields including contact information (`email`, `mobile_no`, `alternate_contact`). No masking or `[restricted]` placeholders.
- **Optional Write Protection**: Set `IITM_EDIT_TOKEN` to require an `X-Edit-Token` header on mutating API calls, or `IITM_READ_ONLY=1` for read-only deployments.

## Optional Excel Reference Import

- `backend/importer.py` and `tools/import_excel.py` read `.xlsx` workbooks with dynamic merged-cell inheritance (vertical, horizontal, and rectangular ranges strictly bounded to their exact merged range).
- Import is also available via `POST /api/import/excel`.
- After import, the workbook may be renamed, moved, or deleted with zero impact on runtime functionality.

## Interactive 3D Floor Zoning & Tile Engine

- `backend/zones.py` computes exact real-world geometry from zone boundary polygons:
  - Shoelace formula for polygon area (m² and sq ft).
  - Sutherland-Hodgman polygon clipping for accurate **full** and **partial** tile counts (default **2 ft × 2 ft** = 4 sq ft/tile; supports 3×3, 4×4, and custom dimensions).
  - Shared-boundary wall deduplication so adjacent zones never generate overlapping partition walls.
  - Dimension resizing scales polygon vertices around the centroid so displayed dimensions always match actual 3D geometry.
- `frontend/src/twin/FloorEditor.tsx` & `Scene.tsx` provide click-to-draw polygon boundaries on the 3D floor, clipped scanline tile grids strictly inside polygons, configurable partition walls, floating zone labels, and RAC-zone associations.
- Deleting a zone **never** deletes RACs, machines, persons, or power connections.

## 3D Model Export

- `backend/export3d.py` exports real triangle geometry (not screenshots) in Wavefront **OBJ (+MTL +texture ZIP)** and binary **STL**.
- Full arena exports include the floor slab, placed RACs, machines, PDUs, optional cables, and deduplicated zone partition walls.

## Reports & Query Builder

- `backend/reports.py` generates **Excel (`.xlsx`)** and **PDF (`.pdf`)** reports from live query results and recorded audit events.

## Key API Endpoints

| Area | Endpoints |
|---|---|
| Health & DB | `GET /api/health`, `GET /api/db/info`, `POST /api/db/backup` |
| Optional Import | `POST /api/import/excel` |
| Search & Explorer | `GET /api/search`, `GET /api/twin/search`, `GET /api/entity/<id>`, `GET /api/entity/<id>/tree`, `GET /api/entity/<id>/paths` |
| CRUD (DB-backed) | `/api/racs`, `/api/machines`, `/api/twin/machine/<id>`, `/api/persons/<id>`, `/api/departments`, `/api/infra/<type>` |
| Floor & Zones | `GET/PUT /api/twin/floor`, `GET/POST /api/twin/zones`, `GET/PATCH/DELETE /api/twin/zones/<id>`, `POST /api/twin/zones/<id>/assign-rac` |
| 3D Twin & Export | `GET /api/twin/scene`, `GET/PUT /api/twin/layout`, `GET /api/twin/export` |
| Query & Reports | `POST /api/query/execute`, `POST /api/query/report`, `GET /api/audit`, `GET /api/reports/activity` |
| Metadata | `GET /api/metadata`, `PUT /api/metadata/overrides` |
