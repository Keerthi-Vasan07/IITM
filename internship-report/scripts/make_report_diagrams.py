"""Generate all 20 mandatory technical diagrams and flowcharts for the IITM Internship Report."""
from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

BASE = Path("internship-report/diagrams")
BG = (255, 255, 255)
NAVY = (15, 41, 74)
BLUE = (37, 99, 235)
LIGHT = (239, 246, 255)
SLATE = (51, 65, 85)
BORDER = (148, 163, 184)
ACCENT = (139, 92, 246)


def font(sz: int, bold=False):
    for p in (("C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf"),):
        try:
            return ImageFont.truetype(p, sz)
        except OSError:
            pass
    return ImageFont.load_default()


def box(d, x, y, w, h, title, sub="", fill=LIGHT, border=BLUE):
    d.rounded_rectangle([x, y, x + w, y + h], radius=10, fill=fill, outline=border, width=2)
    f1, f2 = font(14, True), font(11, False)
    tw = d.textlength(title, font=f1)
    d.text((x + (w - tw) / 2, y + (14 if sub else h / 2 - 8)), title, fill=NAVY, font=f1)
    if sub:
        sw = d.textlength(sub, font=f2)
        d.text((x + (w - sw) / 2, y + 36), sub, fill=SLATE, font=f2)


def arrow(d, x1, y1, x2, y2):
    d.line([x1, y1, x2, y2], fill=SLATE, width=2)
    if abs(x2 - x1) >= abs(y2 - y1):
        s = 1 if x2 > x1 else -1
        d.polygon([(x2, y2), (x2 - 8 * s, y2 - 5), (x2 - 8 * s, y2 + 5)], fill=SLATE)
    else:
        s = 1 if y2 > y1 else -1
        d.polygon([(x2, y2), (x2 - 5, y2 - 8 * s), (x2 + 5, y2 - 8 * s)], fill=SLATE)


def make(sub: str, fname: str, title: str, steps: list[tuple[str, str]]):
    out = BASE / sub / fname
    out.parent.mkdir(parents=True, exist_ok=True)
    W, H = 960, 250
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W - 1, H - 1], outline=(226, 232, 240), width=2)
    d.text((24, 16), title, fill=NAVY, font=font(17, True))
    n = len(steps)
    bw = int((W - 60 - (n - 1) * 24) / n)
    y = 90
    for i, (t, s) in enumerate(steps):
        x = 30 + i * (bw + 24)
        box(d, x, y, bw, 80, t, s)
        if i < n - 1:
            arrow(d, x + bw + 2, y + 40, x + bw + 22, y + 40)
    img.save(out, "PNG")


def main():
    specs = [
        # architecture (4)
        ("architecture", "01-overall-system-architecture.png", "Diagram 1: Overall System Architecture",
         [("React 18 + Vite", "UI + Three.js Twin"), ("Flask REST API", "backend/app.py"),
          ("Engine & BFS", "Dataset + AttributeIndex"), ("WorkbookService", "openpyxl + SyncWatcher"),
          ("SQLite + JSON", "iitm.db + data/*.json")]),
        ("architecture", "14-3d-digital-twin-architecture.png", "Diagram 14: 3D Digital Twin Architecture",
         [("GET /api/twin/scene", "Racks, machines, zones"), ("Zustand Store", "Twin state + selection"),
          ("R3F / Three.js", "Scene.tsx + Rack/PDU"), ("Grid Snap Check", "geometry.ts occupancy"),
          ("OBJ/MTL/STL", "export3d.py meshes")]),
        ("architecture", "17-frontend-backend-communication.png", "Diagram 17: Frontend-Backend Communication",
         [("api.js Client", "REST JSON + X-Edit-Token"), ("Flask Endpoints", "/api/* routes"),
          ("SSE /api/events", "data_changed / layout"), ("DataStore Cache", "Versioned LRU cache"),
          ("UI Auto-Refresh", "Twin + Data Management")]),
        ("architecture", "20-deployment-architecture.png", "Diagram 20: Local & LAN Deployment Architecture",
         [("Vite Build", "frontend/dist assets"), ("MIME Handler", "Strict .js/.css/.json"),
          ("Flask Server", "run.py --host/--port"), ("LAN Clients", "Browser via IPv4:5000"),
          ("Write Guard", "Optional IITM_EDIT_TOKEN")]),
        # workflows (9)
        ("workflows", "02-complete-application-workflow.png", "Diagram 2: Complete Application Workflow",
         [("Overview KPIs", "Live capacity & counts"), ("Search / Explore", "Global + BFS paths"),
          ("Query Builder", "Filters, joins, reports"), ("3D Digital Twin", "Inspect, move, edit"),
          ("Data Management", "Workbook & SQLite sync")]),
        ("workflows", "03-data-processing-pipeline.png", "Diagram 3: Infrastructure Data Processing Pipeline",
         [("Excel / UI Edit", "Workbook or API"), ("Merged-Cell Expand", "Anchor propagation"),
          ("ID Registry", "Stable ID preservation"), ("SQLite + JSON", "Atomic write & sync"),
          ("DataStore Reload", "Index & graph rebuild")]),
        ("workflows", "04-excel-to-json-flow.png", "Diagram 4: Excel-to-JSON Data Flow",
         [("dataset_v1.xlsx", "RAC worksheets"), ("generate_json_v2", "Entity & edge extraction"),
          ("id_registry.json", "Stable ID mapping"), ("data/*.json", "Node & edge snapshots"),
          ("iitm.db", "SQLite persistence")]),
        ("workflows", "12-query-builder-workflow.png", "Diagram 12: Advanced Query Builder Workflow",
         [("1. Start Entity", "from.entity / ids"), ("2. Where Filter", "AND / OR / NOT / Exists"),
          ("3. Expand Steps", "Multi-hop relationships"), ("4. Calculate & Group", "Measures + group_by"),
          ("5. Sort & Export", "Table, Chart, XLSX/PDF")]),
        ("workflows", "13-query-validation-execution.png", "Diagram 13: Query Validation & Execution",
         [("Spec JSON", "POST /api/query/validate"), ("Schema Check", "Fields, ops, paths"),
          ("Execute", "backend/engine.py"), ("Paginate", "50 rows/page + cache"),
          ("Report Gen", "openpyxl / ReportLab")]),
        ("workflows", "15-floor-layout-editing-workflow.png", "Diagram 15: Floor Layout Editing Workflow",
         [("Floor Layout Editor", "2D orthographic canvas"), ("Floor Properties", "Shape, size, material"),
          ("Draw Walls/Bounds", "Snap + exact ft entry"), ("Auto Zone + Tiles", "2×2 ft clipped grid"),
          ("Back to 3D View", "Live Three.js update")]),
        ("workflows", "16-grid-snapping-process.png", "Diagram 16: Grid-Snapped RAC Placement Process",
         [("Drag Closed RAC", "Pause OrbitControls"), ("Compute Grid Step", "Zone tile or room grid"),
          ("Occupied Cells", "4-corner footprint check"), ("Ghost Preview", "Blue valid / Red invalid"),
          ("Persist Layout", "layout.json + SQLite")]),
        ("workflows", "18-data-update-sync-process.png", "Diagram 18: Bidirectional Data Update & Sync",
         [("3D or Sheet Edit", "PUT machine / POST save"), ("WorkbookService", "Backup + openpyxl write"),
          ("Regenerate JSON", "data/*.json + Registry"), ("Sync SQLite", "db.bootstrap_from_json"),
          ("SSE Broadcast", "Refresh Twin & Sheets")]),
        ("workflows", "19-testing-workflow.png", "Diagram 19: Verification & Testing Workflow",
         [("Isolated Temp Env", "Copy data + workbook"), ("Pytest Suites", "Backend API, BFS, sync"),
          ("Benchmarks", "Linear vs O(1) index"), ("Vite Build", "Typecheck & bundle"),
          ("Live Browser Check", "Puppeteer captures")]),
        # data-model (3)
        ("data-model", "05-entity-relationship-diagram.png", "Diagram 5: Infrastructure Entity-Relationship Model",
         [("PERSON", "ASSOCIATED_WITH"), ("MACHINE", "INSTALLED_IN -> RAC"),
          ("PDU", "CONNECTED_TO_PDU"), ("SOCKET -> UPS", "CONNECTED_TO_*"),
          ("MCB -> DB", "Electrical supply")]),
        ("data-model", "10-relationship-traversal.png", "Diagram 10: Undirected Relationship Traversal",
         [("Start Node", "Any entity type"), ("out_adj", "Forward neighbours"),
          ("in_adj", "Reverse neighbours"), ("Semantic Labels", "Original edge preserved"),
          ("Visited Set", "Cycle-free paths")]),
        ("data-model", "11-electrical-power-chain.png", "Diagram 11: Electrical Power Supply Chain",
         [("MACHINE", "Branch 1 / Branch 2"), ("PDU", "CONNECTED_TO_PDU"),
          ("SOCKET", "CONNECTED_TO_SOCKET"), ("UPS -> MCB", "CONNECTED_TO_*"),
          ("DB", "Distribution Board")]),
        # algorithms (4)
        ("algorithms", "06-graph-construction-workflow.png", "Diagram 6: Graph Construction Workflow (O(V + E))",
         [("Load data/*.json", "Parse V entity nodes"), ("Load edges.json", "Validate E edges"),
          ("Build out_adj", "Forward adjacency dict"), ("Build in_adj", "Reverse adjacency dict"),
          ("Sort & Freeze", "Dataset ready")]),
        ("algorithms", "07-bfs-algorithm-flowchart.png", "Diagram 7: Breadth-First Search (BFS) Flowchart",
         [("Init Queue", "[(start_id, 0, [])]"), ("Visited = {start}", "Prevent cycles"),
          ("Pop Left", "Check depth < max"), ("Scan Neighbours", "out_adj + in_adj"),
          ("Enqueue Unvisited", "Record hop & path")]),
        ("algorithms", "08-attribute-indexing-architecture.png", "Diagram 8: Dynamic Attribute Indexing Architecture",
         [("Node Records", "Flat + nested attrs"), ("Normalize", "lower email / mobile"),
          ("by_attr & global", "O(1) hash maps"), ("token_index", "Candidate narrowing"),
          ("Incremental API", "index_node / remove")]),
        ("algorithms", "09-indexed-search-workflow.png", "Diagram 9: Indexed Search + BFS Workflow",
         [("User Query", "Email/mobile/name/ID"), ("AttributeIndex", "O(1) exact lookup"),
          ("Start Node(s)", "Unique or ambiguous"), ("Undirected BFS", "O(V + E) traversal"),
          ("Connected Results", "Nodes + power paths")]),
    ]
    for sub, fname, title, steps in specs:
        make(sub, fname, title, steps)
    print(f"GENERATED {len(specs)} DIAGRAMS.")


if __name__ == "__main__":
    main()
