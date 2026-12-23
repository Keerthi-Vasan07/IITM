# IITM Infrastructure Intelligence + 3D Digital Twin

A unified application integrating the supplied Infrastructure Intelligence system and the supplied 3D rack-layout application. The 3D Digital Twin is the primary interface; the original management application remains available under **Infrastructure Management**.

## Architecture

- **Central infrastructure source of truth:** `IITM-Infrastructure-Intelligence/dataset_v1.xlsx`.
- **Generated graph:** `IITM-Infrastructure-Intelligence/data/*.json`, produced by the existing `generate_json_v2.py` generator.
- **Infrastructure API and management UI:** the original Flask/React application, mounted at `/management` by the unified FastAPI gateway.
- **3D API and floor layout:** the original FastAPI/SQLAlchemy application in `3d-twin/backend`, retaining the floor-zone and RAC layout editor.
- **Primary frontend:** the original React + TypeScript + React Three Fiber application in `3d-twin/frontend`.

The 3D client reads a single snapshot from `/management/api/3d/snapshot`. Machine, Person, RAC and PDU data and relationships are not copied into a second editable inventory database. The 3D SQLite database stores floor-layout metadata only. Actual machine rack positions and machine-to-PDU links come from the central infrastructure graph.

## Requirements

- Python 3.10 or newer
- Node.js 18 or newer
- npm

## Windows quick start

1. Extract the ZIP.
2. Open the extracted folder in VS Code.
3. Run `start.bat`.
4. Open the Vite URL printed in the terminal, normally `http://127.0.0.1:5173`.

## Linux / macOS quick start

```bash
chmod +x start.sh
./start.sh
```

The script builds the mounted management frontend, installs Python and Node dependencies, starts the unified API at `http://127.0.0.1:8000`, and starts Vite at `http://127.0.0.1:5173`.

## Production build

```bash
./build.sh
cd 3d-twin/backend
uvicorn app:app --host 0.0.0.0 --port 8000
```

After both frontends are built, FastAPI serves the 3D frontend at `/` and mounts the original management frontend at `/management/`.

## Access and editing

Optional environment variables (the `.env.example` file is a reference; export/set these variables in the shell before starting):

- `IITM_DATA_DIR`: override the JSON graph directory.
- `IITM_WORKBOOK_PATH`: override the source Excel workbook path.
- `IITM_STORAGE_DIR`: override saved-query/history storage.
- `IITM_ACCESS_TOKEN`: shared token for restricted contact fields (`X-Access-Token`).
- `IITM_EDIT_TOKEN`: optional token required for 3D machine/person edits (`X-Edit-Token`).
- `IITM_ALLOW_CONTACTS=1`: local development only; disables contact masking.

The 3D app has an **Access** tab for entering the contact and edit tokens for the current browser session. In PowerShell, set them with `$env:IITM_ACCESS_TOKEN="..."` and `$env:IITM_EDIT_TOKEN="..."`; in Linux, use `export IITM_ACCESS_TOKEN="..."` and `export IITM_EDIT_TOKEN="..."`. Sensitive contact fields remain masked unless access is authorised.

Edits made in the 3D machine panel are written to the original workbook and the existing JSON generator is run to refresh the graph. The edit endpoint validates the entity and field mapping and rejects changes that would merge separate Person records or duplicate a machine number within a RAC. Keep regular backups of the workbook.

## 3D layout and data rules

- Actual RAC IDs, machine IDs, rack positions, PDU IDs and relationship edges are sourced from the infrastructure graph.
- Actual RACs start **unplaced** in the 3D floor editor because the supplied workbook contains no verified physical room coordinates. Place each RAC in the conceptual layout before using camera navigation to it. These coordinates are layout metadata, not verified physical locations.
- Rack positions such as `P40`, `P39` are visualised from the recorded position rows. If the machine's `u_size` is not recorded, the visual span is derived from its recorded position list and explicitly labelled as unrecorded U size. It is not written back as a recorded U size.
- Vertical PDU strips are visual representations of actual PDU entities. Outlet counts are not drawn because the source workbook does not record total PDU sockets.
- Animated dashed cables represent only recorded `MACHINE -> PDU` relationships. They are not electrical-flow simulations. Other electrical relationships remain in the original relationship explorer.
- Power values are recorded/rated Watts, not measured electricity consumption.
- No person records are merged by similarity.

## Existing functionality retained

The original management project remains in `IITM-Infrastructure-Intelligence/`, including its query engine, analytics, relationship explorer, data-quality checks, saved queries, query history, Excel generator, tests, docs, legacy files and source data. The original 3D project remains in `3d-twin/`, including its procedural rack models, floor zones, camera controls, layout placement APIs and tests.

## Validation status and known limitations

This integration was source-audited and Python files were syntax-compiled. A full runtime test/build could not be completed in the build environment because Python Flask and the npm dependency cache were unavailable and outbound package installation was blocked. Run the test commands below in an environment with network/package access before deploying:

```bash
cd IITM-Infrastructure-Intelligence
python -m pytest tests -q
cd ../3d-twin/backend
python -m pytest -q
cd ../frontend
npm ci && npm run build
```

The supplied 3D project has no GLB/GLTF/FBX assets; rack and equipment visuals are procedural. The unified app preserves that implementation. The floor-plan zones, room dimensions and procedural rack dimensions are inherited conceptual layout values and must not be treated as a surveyed IITM room plan.
