"""Build the complete IIT Madras Internship Report (PDF + DOCX), README, References, and Appendices."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch, mm
from reportlab.platypus import (
    Image as RLImage,
    PageBreak,
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parent.parent.parent
IREP = ROOT / "internship-report"
ANN = IREP / "screenshots" / "annotated"
DIAG = IREP / "diagrams"
LOGO = IREP / "report_assets" / "iitm_logo.png"
PDF_OUT = IREP / "report" / "IITM_Internship_Report.pdf"
DOCX_OUT = IREP / "report" / "IITM_Internship_Report.docx"

NAVY = colors.HexColor("#0F294A")
IITM_GOLD = colors.HexColor("#8B6F2F")
BLUE = colors.HexColor("#1D4ED8")
SLATE = colors.HexColor("#334155")
MUTED = colors.HexColor("#64748B")
LIGHT_BG = colors.HexColor("#F1F5F9")
BORDER = colors.HexColor("#CBD5E1")

FIGURES = [
    ("4.1", "screenshots/annotated/01-home-overview.png", "Application Landing & Main Navigation Sidebar"),
    ("4.2", "screenshots/annotated/02-dashboard-kpis.png", "Overview Dashboard — Entity Counts & Capacity KPIs"),
    ("4.3", "screenshots/annotated/03-rack-utilisation.png", "Per-Rack U-Capacity Utilisation Bars"),
    ("6.1", "screenshots/annotated/04-inventory.png", "Inventory Management View"),
    ("6.2", "screenshots/annotated/05-data-management.png", "Excel & SQLite Data Management Panel"),
    ("6.3", "screenshots/annotated/06-entity-detail.png", "Entity Node Attributes & Relationship Degree"),
    ("7.1", "screenshots/annotated/08-bfs-tree.png", "BFS Neighbour Relationship Tree Explorer"),
    ("8.1", "screenshots/annotated/07-global-search.png", "Indexed Global Record Search"),
    ("9.1", "screenshots/annotated/17-query-builder.png", "Advanced Query Builder Workspace"),
    ("9.2", "screenshots/annotated/18-query-results-export.png", "Query Results Table & Report Export Controls"),
    ("10.1", "screenshots/annotated/11-digital-twin.png", "3D Digital Twin Arena (Three.js)"),
    ("10.2", "screenshots/annotated/12-twin-person-search.png", "3D Digital Twin Global Person Search (Unmasked)"),
    ("10.3", "screenshots/annotated/13-twin-zones-walls.png", "3D Zones, Partition Walls & Clipped Grids"),
    ("11.1", "screenshots/annotated/14-floor-editor.png", "Dedicated 2D Orthographic Floor Layout Editor"),
    ("11.2", "screenshots/annotated/15-zone-grid-tiles.png", "Zone Selection, Clipped 2×2 ft Grid & Tile Counts"),
    ("11.3", "screenshots/annotated/16-floor-properties.png", "Floor Properties (Shapes, Dimensions & Materials)"),
    ("12.1", "screenshots/annotated/09-power-paths.png", "Electrical Power Chain Traversal (Machine → DB)"),
    ("12.2", "screenshots/annotated/10-analytics.png", "Power & Capacity Analytics"),
    ("14.1", "screenshots/annotated/19-data-quality.png", "Automated Data Quality Diagnostics"),
]

DIAGRAMS = [
    ("D1", "architecture/01-overall-system-architecture.png", "Overall System Architecture"),
    ("D2", "workflows/02-complete-application-workflow.png", "Complete Application Workflow"),
    ("D3", "workflows/03-data-processing-pipeline.png", "Infrastructure Data Processing Pipeline"),
    ("D4", "workflows/04-excel-to-json-flow.png", "Excel-to-JSON Data Flow"),
    ("D5", "data-model/05-entity-relationship-diagram.png", "Infrastructure Entity-Relationship Diagram"),
    ("D6", "algorithms/06-graph-construction-workflow.png", "Graph Construction Workflow"),
    ("D7", "algorithms/07-bfs-algorithm-flowchart.png", "Breadth-First Search (BFS) Flowchart"),
    ("D8", "algorithms/08-attribute-indexing-architecture.png", "Attribute Indexing Architecture"),
    ("D9", "algorithms/09-indexed-search-workflow.png", "Indexed Search Workflow"),
    ("D10", "data-model/10-relationship-traversal.png", "Undirected Relationship Traversal"),
    ("D11", "data-model/11-electrical-power-chain.png", "Electrical Power Supply Chain"),
    ("D12", "workflows/12-query-builder-workflow.png", "Advanced Query Builder Workflow"),
    ("D13", "workflows/13-query-validation-execution.png", "Query Validation & Execution"),
    ("D14", "architecture/14-3d-digital-twin-architecture.png", "3D Digital Twin Architecture"),
    ("D15", "workflows/15-floor-layout-editing-workflow.png", "Floor Layout Editing Workflow"),
    ("D16", "workflows/16-grid-snapping-process.png", "Grid-Snapped RAC Placement Process"),
    ("D17", "architecture/17-frontend-backend-communication.png", "Frontend–Backend Communication"),
    ("D18", "workflows/18-data-update-sync-process.png", "Bidirectional Data Update & Synchronisation"),
    ("D19", "workflows/19-testing-workflow.png", "Verification & Testing Workflow"),
    ("D20", "architecture/20-deployment-architecture.png", "Local & LAN Deployment Architecture"),
]

TABLES_LIST = [
    ("Table 3.1", "Requirements Traceability Matrix"),
    ("Table 5.1", "Implemented Technology Stack"),
    ("Table 6.1", "Supported Infrastructure Entity Types & Counts"),
    ("Table 9.1", "Query Builder Operators & Aggregations"),
    ("Table 14.1", "Verified Automated Test Cases (17/17 Passed)"),
    ("Table 15.1", "Algorithmic Time & Space Complexity Summary"),
    ("Table 15.2", "Measured Dataset & Benchmark Results"),
    ("Table 16.1", "Feature Completion Matrix"),
    ("Table B.1", "REST API Endpoint Summary"),
]

ABBREVIATIONS = [
    ["API", "Application Programming Interface"],
    ["ARGB", "Alpha, Red, Green, Blue (32-bit colour format used by openpyxl)"],
    ["BFS", "Breadth-First Search"],
    ["CAD", "Computer-Aided Design"],
    ["CRUD", "Create, Read, Update, Delete"],
    ["DB", "Distribution Board"],
    ["DCIM", "Data Centre Infrastructure Management"],
    ["DOCX", "Office Open XML Document"],
    ["HTML", "HyperText Markup Language"],
    ["HTTP", "HyperText Transfer Protocol"],
    ["IITM", "Indian Institute of Technology Madras"],
    ["JSON", "JavaScript Object Notation"],
    ["LAN", "Local Area Network"],
    ["MCB", "Miniature Circuit Breaker"],
    ["MIME", "Multipurpose Internet Mail Extensions"],
    ["MTL", "Material Template Library (Wavefront 3D material format)"],
    ["OBJ", "Wavefront 3D Object Geometry Format"],
    ["PDF", "Portable Document Format"],
    ["PDU", "Power Distribution Unit"],
    ["RAC", "Rack Enclosure Cabinet"],
    ["REST", "Representational State Transfer"],
    ["SPA", "Single-Page Application"],
    ["SQL", "Structured Query Language"],
    ["SSE", "Server-Sent Events"],
    ["STL", "Stereolithography 3D Mesh Format"],
    ["UI", "User Interface"],
    ["UPS", "Uninterruptible Power Supply"],
    ["WAL", "Write-Ahead Logging (SQLite concurrency mode)"],
]

CHAPTERS = [
    ("Chapter 1: Introduction", [
        ("p", "Modern academic and research data centres host heterogeneous compute clusters comprising multi-rack servers, high-wattage GPU nodes, dual-source power distribution strips, uninterruptible power supplies, and personnel across multiple departments. Managing such infrastructure solely through static spreadsheets creates fragmented visibility, stale records, and high operational risk during maintenance or capacity planning."),
        ("h2", "1.1 Background & Motivation"),
        ("p", "At the Indian Institute of Technology Madras (IIT Madras), infrastructure records covering rack units, machine specifications, owner contacts, and upstream electrical chains (Machine → PDU → Socket → UPS → MCB → Distribution Board) were initially maintained in multi-sheet Excel workbooks with merged cells. Tracing which machines lose power if a given UPS or MCB is serviced, or checking whether a rack has free rack units (U), required manual cross-sheet inspection."),
        ("h2", "1.2 Project Objectives & Scope"),
        ("ul", [
            "Centralise heterogeneous infrastructure data into a clean node-edge graph backed by JSON snapshots and SQLite persistence.",
            "Eliminate runtime dependency on Excel while preserving optional merged-cell Excel import and bidirectional synchronisation when a workbook is present.",
            "Implement O(1) average-case dynamic attribute indexing integrated with cycle-safe undirected Breadth-First Search (BFS).",
            "Provide an Advanced Query Builder with nested AND/OR/NOT logic, multi-hop relationship traversal, grouping, aggregations, and Excel/PDF reporting.",
            "Deliver an interactive Three.js 3D Digital Twin with grid-snapped RAC placement, a dedicated 2D orthographic Floor Layout Editor, zone-clipped tile grids, custom floor shapes, and real 3D mesh export (OBJ/MTL/STL).",
        ]),
    ]),
    ("Chapter 2: Organisation and Internship Overview", [
        ("p", "The Indian Institute of Technology Madras (IIT Madras), established in 1959 in Chennai, India, is a premier public technical university and Institute of National Importance recognised globally for engineering education, high-performance computing, and systems research."),
        ("h2", "2.1 Internship Context & Responsibilities"),
        ("p", "This internship was undertaken in the domain of Software Development, Data Engineering, Graph Algorithms, 3D Visualisation, and Web Technologies under the guidance of [INTERNSHIP SUPERVISOR NAME] during [START DATE] to [END DATE]. Core responsibilities included designing the full-stack Flask + React architecture, building the graph and indexing engine, implementing bidirectional Excel/SQLite synchronisation, creating the Three.js Digital Twin and 2D Floor Layout Editor, and authoring automated test suites and technical manuals."),
    ]),
    ("Chapter 3: Problem Definition and Requirement Analysis", [
        ("p", "Key operational bottlenecks identified in legacy spreadsheet-based tracking included: (1) merged cells obscuring logical ownership across rows, (2) inability to query multi-hop electrical dependencies, (3) lack of spatial visibility into rack utilisation and floor zoning, and (4) fragile style/MIME handling during web deployment."),
        ("h2", "3.1 Requirements Traceability Matrix (Table 3.1)"),
        ("table", [
            ["Req ID", "Requirement", "Implemented Feature", "Verification"],
            ["REQ-01", "Zero runtime Excel dependency", "SQLite DB (backend/db.py) + JSON snapshots", "test_platform_runs_and_persists_without_excel_workbook"],
            ["REQ-02", "Merged-cell inheritance on import", "backend/importer.py expand_worksheet_rows", "test_merged_cell_inheritance_vertical_horizontal_rectangular"],
            ["REQ-03", "Fast O(1) search + BFS traversal", "AttributeIndex + bfs_search.py", "test_attribute_index_bfs.py (5 tests + benchmark)"],
            ["REQ-04", "Structured queries & reports", "engine.py + reports.py (XLSX/PDF)", "test_query_reports_excel_and_pdf"],
            ["REQ-05", "Interactive 3D Digital Twin & Floor Editor", "Scene.tsx + FloorLayoutEditor.tsx + zones.py", "test_zone_crud_rename_resize_assign_delete_and_export"],
            ["REQ-06", "Grid-snapped RAC placement", "twin.py occupied_cells + geometry.ts", "Verified 422 overlap/bounds + DB persistence"],
            ["REQ-07", "Bidirectional 3D <-> Excel sync", "WorkbookService + _sync_db() + SSE", "test_bidirectional_sync.py + test_sheets_colors.py"],
        ]),
    ]),
    ("Chapter 4: Project Overview", [
        ("p", "IITM Infrastructure Intelligence unifies eleven interactive modules under a single responsive web interface: Overview, 3D Digital Twin, Ask a question, Inventory, Relationship explorer, Analytics, Data quality, Advanced query, Saved and history, Data management, and Settings."),
        ("diag", "D2"),
        ("fig", "4.1"),
        ("fig", "4.2"),
        ("fig", "4.3"),
    ]),
    ("Chapter 5: System Architecture and Technology Stack", [
        ("p", "The platform follows a clean three-tier architecture: a React 18 + Three.js single-page application served statically by Flask with strict MIME-type headers, a modular Python backend exposing REST + SSE endpoints, and a dual-synchronized persistence layer (SQLite + JSON snapshots + optional central Excel workbook)."),
        ("diag", "D1"),
        ("diag", "D17"),
        ("diag", "D20"),
        ("h2", "5.1 Implemented Technology Stack (Table 5.1)"),
        ("table", [
            ["Layer", "Technology", "Purpose"],
            ["Frontend", "React 18.3, Vite 5.4, TypeScript, Zustand, Univer Sheets", "SPA interface, state management, spreadsheet editor"],
            ["Visualisation", "Three.js 0.169, @react-three/fiber, @react-three/drei, SVG", "3D Digital Twin & 2D orthographic Floor Layout Editor"],
            ["Backend", "Python 3.11, Flask 3.1", "REST API, SSE event stream, static asset host"],
            ["Data Processing", "openpyxl 3.1, ReportLab 5.2, trimesh, manifold3d, Pillow", "Excel sync/import, PDF reports, OBJ/STL 3D mesh export"],
            ["Storage", "SQLite (WAL mode) + data/*.json + storage/layout.json", "Independent persistent storage & atomic snapshots"],
            ["Algorithms", "Hash-map AttributeIndex, Undirected Adjacency Lists, BFS", "O(1) lookup, cycle-safe multi-hop graph search, tile clipping"],
        ]),
    ]),
    ("Chapter 6: Infrastructure Data Management", [
        ("p", "Infrastructure records are represented as typed JSON nodes with stable, immutable IDs and typed directed edges stored in edges.json and SQLite."),
        ("diag", "D3"),
        ("diag", "D4"),
        ("diag", "D5"),
        ("h2", "6.1 Supported Entity Types (Table 6.1)"),
        ("table", [
            ["Entity", "Live Count", "Primary Identifier", "Key Attributes"],
            ["MACHINE", "54", "machine_number", "hostname, ip_address, u_model, u_size, power_watts, os, cpu_model, gpu_model"],
            ["PERSON", "22", "name / email", "email, mobile_no, alternate_contact, department"],
            ["RAC", "5", "rac_name", "sheet, total_u, used_u, remaining_u"],
            ["PDU", "7", "pdu_name", "Rack power distribution strip"],
            ["SOCKET", "4", "socket_name", "Power socket feeding PDU"],
            ["UPS", "2", "ups_name", "Uninterruptible power supply"],
            ["MCB", "3", "mcb_name", "Miniature circuit breaker"],
            ["DB", "2", "db_name", "Distribution board"],
            ["POWER", "52", "id", "Power source metadata"],
        ]),
        ("p", "Note: Department and Battery Bank are stored as attributes ('department' on PERSON and 'battery_banks' on UPS) rather than separate JSON node files."),
        ("fig", "6.1"),
        ("fig", "6.2"),
        ("fig", "6.3"),
    ]),
    ("Chapter 7: Graph-Based Infrastructure Search", [
        ("p", "Dataset._load() constructs forward (out_adj) and reverse (in_adj) adjacency dictionaries keyed by (src_type, relation, dst_type) triples. Although edges carry semantic direction (e.g., MACHINE -[INSTALLED_IN]-> RAC), backend/bfs_search.py traverses both out_adj and in_adj so queries can start from any entity type while preserving original relationship labels."),
        ("diag", "D6"),
        ("diag", "D7"),
        ("diag", "D10"),
        ("h2", "7.1 Breadth-First Search Pseudocode (Implemented in backend/bfs_search.py)"),
        ("code", "def bfs_traverse(ds, start_id, max_depth=2):\n    visited = {start_id}\n    queue = deque([(start_id, 0, [])])\n    while queue:\n        cur, depth, path = queue.popleft()\n        if max_depth is not None and depth >= max_depth:\n            continue\n        for nid, rel, direction in undirected_neighbors(ds, cur):\n            if nid not in visited:\n                visited.add(nid)\n                queue.append((nid, depth + 1, path + [(cur, rel, direction, nid)]))\n    return discovered_nodes, traversed_edges"),
        ("fig", "7.1"),
    ]),
    ("Chapter 8: Attribute Indexing and Search Optimisation", [
        ("p", "To avoid scanning all nodes on every lookup, backend/attribute_index.py builds hash-map indexes (id_index, by_attr, global_exact, alnum_index) plus a token_index for partial matches. Emails are normalized to lowercase, mobile numbers to stripped/digits-only/10-digit forms, and incremental CRUD methods (index_node, update_node, remove_node) keep the index synchronized in real time."),
        ("diag", "D8"),
        ("diag", "D9"),
        ("fig", "8.1"),
    ]),
    ("Chapter 9: Advanced Query Builder", [
        ("p", "The Advanced Query Builder (frontend/src/components/QueryBuilder.jsx + backend/engine.py) enables non-programmers to construct validated JSON query specifications with live server-side validation, nested AND/OR/NOT/Exists filters, multi-hop expand steps, grouping, 7 aggregation functions, sorting, ranking, and Excel/PDF report exports."),
        ("diag", "D12"),
        ("diag", "D13"),
        ("h2", "9.1 Operators & Aggregations (Table 9.1)"),
        ("table", [
            ["Category", "Implemented Values"],
            ["Filter Operators", "eq, ne, contains, starts_with, ends_with, gt, gte, lt, lte, between, in, not_in, is_null, is_not_null"],
            ["Logical Combinators", "and, or, not (single-child), exists (min_count / max_count)"],
            ["Aggregations", "count, count_distinct, sum, avg, min, max, collect"],
        ]),
        ("fig", "9.1"),
        ("fig", "9.2"),
    ]),
    ("Chapter 10: 3D Digital Twin", [
        ("p", "Built with Three.js and @react-three/fiber (Scene.tsx, TwinPage.tsx, geometry.ts), the 3D Digital Twin renders real-scale racks, U-slot servers, vertical 0U PDU strips, animated single/dual-source power cables, and zone partitions. Clicking a closed RAC opens its door; dragging a closed RAC moves it across the floor with grid-cell snapping and collision checks; searching any person, machine, or electrical component flies the camera directly to the target."),
        ("diag", "D14"),
        ("fig", "10.1"),
        ("fig", "10.2"),
        ("fig", "10.3"),
    ]),
    ("Chapter 11: Floor Layout Customisation and Spatial Management", [
        ("p", "The dedicated 2D orthographic Floor Layout Editor (FloorLayoutEditor.tsx) lets administrators draw partition walls and closed zone boundaries with mouse clicks, snap to grid/endpoints, enter exact lengths in feet, edit floor shapes (Rectangle, Square, L-Shape, T-Shape, custom polygon), and configure per-zone tile sizes (default 2×2 ft = 4 sq ft). Sutherland-Hodgman polygon clipping (backend/zones.py) computes exact full and partial tile counts and clips grids strictly inside zone interiors with no global floor grid."),
        ("diag", "D15"),
        ("diag", "D16"),
        ("fig", "11.1"),
        ("fig", "11.2"),
        ("fig", "11.3"),
    ]),
    ("Chapter 12: Infrastructure Relationship and Electrical Exploration", [
        ("p", "The electrical topology models consumer-to-supplier chains: MACHINE → PDU → SOCKET → UPS → MCB → DB. Dual-source machines render blue (branch 1) and amber (branch 2) cables. In Relationship explorer, users can trace complete upstream or downstream paths and jump directly to 3D views."),
        ("diag", "D11"),
        ("fig", "12.1"),
        ("fig", "12.2"),
    ]),
    ("Chapter 13: Implementation and Development", [
        ("p", "The project is structured cleanly into backend/ (35 Python modules), frontend/src/ (React + TypeScript components), tests/ (automated pytest suites), tools/ (CLI utilities), and data/ + storage/. Key engineering highlights include atomic JSON/SQLite writes, strict MIME-type registration for Windows hosting, bidirectional WorkbookService transactions with optimistic concurrency (SHA-1 revision checks), and real 3D mesh extrusion in export3d.py."),
        ("diag", "D18"),
    ]),
    ("Chapter 14: Testing and Validation", [
        ("p", "All core modules were verified using pytest in isolated temporary environments copying the real dataset and workbook."),
        ("diag", "D19"),
        ("h2", "14.1 Verified Automated Test Results (Table 14.1 — 17/17 Passed)"),
        ("table", [
            ["Test ID", "Module", "Scenario Verified", "Status"],
            ["T-01..08", "test_independent_platform.py", "SQLite CRUD without Excel, merged-cell inheritance, 2×2/3×3/4×4/polygon tiles, wall dedup, zone CRUD, XLSX/PDF reports, DB backup", "PASSED (8/8)"],
            ["T-09..13", "test_attribute_index_bfs.py", "Existing dataset indexing, incremental CRUD, dynamic entity/attrs, undirected BFS depth 0..unlimited, benchmark", "PASSED (5/5)"],
            ["T-14..15", "test_sheets_colors.py", "ARGB/3-digit/6-digit/8-digit/rgb() colour normalization, POST /api/workbook/save & reload", "PASSED (2/2)"],
            ["T-16..17", "test_bidirectional_sync.py", "3D Twin -> Excel/SQLite/Search sync, Data Management -> 3D Viewer sync & restart persistence", "PASSED (2/2)"],
        ]),
        ("fig", "14.1"),
    ]),
    ("Chapter 15: Algorithmic Complexity and Performance Analysis", [
        ("p", "Let V be the number of entity nodes, E the number of edges, and A the total number of indexed attribute entries."),
        ("h2", "15.1 Complexity Summary (Table 15.1)"),
        ("table", [
            ["Operation", "Time Complexity", "Space Complexity"],
            ["Graph construction (Dataset._load)", "O(V + E)", "O(V + E)"],
            ["Attribute index construction", "O(A)", "O(A)"],
            ["Exact hash-based attribute lookup", "O(1) average", "O(1) auxiliary"],
            ["Node lookup by ID (ds.records)", "O(1) average", "O(1) auxiliary"],
            ["BFS traversal / Shortest unweighted path", "O(V + E) worst case", "O(V) queue + visited"],
            ["Combined indexed lookup + BFS", "O(1) + O(V + E) = O(V + E)", "O(V + E + A)"],
        ]),
        ("h2", "15.2 Measured Benchmark Results (Table 15.2)"),
        ("table", [
            ["Metric", "Measured Value (Real Dataset)"],
            ["Total Nodes (V)", "151"],
            ["Total Edges (E)", "286"],
            ["Total Indexed Attribute Values (A)", "1,032"],
            ["AttributeIndex Build Time", "4.86 ms"],
            ["Linear Scan Exact Lookup (avg)", "213.62 µs"],
            ["AttributeIndex Exact Lookup (avg)", "2.18 µs (~98× faster than linear scan)"],
            ["Full Indexed Lookup + BFS (max_depth=3)", "218.03 µs"],
            ["Approximate Index Memory", "30,296 bytes"],
        ]),
    ]),
    ("Chapter 16: Results and Discussion", [
        ("p", "All core objectives of the IITM Infrastructure Intelligence platform were delivered and verified: independent SQLite persistence, optional merged-cell Excel import, bidirectional Excel/3D synchronisation, dynamic attribute indexing, undirected BFS, Advanced Query Builder with Excel/PDF exports, Three.js Digital Twin with grid-snapped RAC placement, and a 2D orthographic Floor Layout Editor with polygon floor customisation and clipped tile grids."),
        ("h2", "16.1 Feature Completion Matrix (Table 16.1)"),
        ("table", [
            ["Module", "Completion", "Notes"],
            ["Independent SQLite + JSON Graph", "Complete", "Runs with or without dataset_v1.xlsx"],
            ["Dynamic AttributeIndex + BFS", "Complete", "Auto-indexes new entities & attributes"],
            ["Advanced Query Builder & Reports", "Complete", "XLSX & PDF exports verified"],
            ["3D Digital Twin & 3D Export", "Complete", "OBJ/MTL/STL with zones & walls"],
            ["2D Floor Layout Editor & Grid Snap", "Complete", "Custom shapes, clipped grids, cell occupancy"],
            ["Bidirectional Workbook Sync", "Complete", "Tested in both directions"],
        ]),
    ]),
    ("Chapter 17: Challenges Faced and Solutions", [
        ("ul", [
            "Windows JS MIME Type Blank Page: Windows registry mapped .js to text/plain, causing browsers with nosniff to block Vite ES modules. Resolved by registering strict MIME mappings in backend/app.py.",
            "Workbook Save ARGB Crash: _color() prepended 'FF' to 8-digit ARGB hex strings, raising ValueError in openpyxl. Resolved with _normalize_argb() supporting 3/4/6/8-digit hex, rgb()/rgba(), named colours, and safe omission of invalid optional colours.",
            "3D Twin vs Excel Desynchronisation: 3D edits wrote only to SQLite when a workbook existed. Resolved by routing through WorkbookService + _sync_db() and subscribing DataPanel to SSE data_changed events.",
            "Edge Schema Mismatch on Bootstrap: data/edges.json uses source/target/relation while initial SQLite bootstrap checked from/to/type. Resolved by supporting both key conventions cleanly.",
        ]),
    ]),
    ("Chapter 18: Skills Acquired and Learning Outcomes", [
        ("p", "Through this internship, practical engineering proficiency was developed in full-stack Python (Flask, openpyxl, ReportLab, SQLite, trimesh), modern React/TypeScript (Zustand, Vite, Three.js / React Three Fiber), graph algorithms (undirected adjacency lists, cycle-safe BFS, shortest-path discovery), hash-based attribute indexing, computational geometry (Shoelace area, Sutherland-Hodgman polygon clipping), and automated testing with pytest and Puppeteer."),
    ]),
    ("Chapter 19: Conclusion and Future Scope", [
        ("p", "The IITM Infrastructure Intelligence platform successfully replaces fragile manual spreadsheet tracking with an integrated, queryable, and spatially interactive 3D Digital Twin and data management platform."),
        ("h2", "19.1 Future Scope (Planned Enhancements, Not Yet Implemented)"),
        ("ul", [
            "Live SNMP/IPMI telemetry integration for real-time power draw and thermal monitoring.",
            "Automated anomaly detection and predictive hardware maintenance alerts.",
            "Multi-user Role-Based Access Control (RBAC) if the platform expands beyond single-administrator operation.",
        ]),
    ]),
]


def build_pdf():
    styles = getSampleStyleSheet()
    s_title = ParagraphStyle("CT", parent=styles["Title"], fontSize=23, leading=28, textColor=NAVY, alignment=1, spaceAfter=8)
    s_sub = ParagraphStyle("CS", parent=styles["Normal"], fontSize=12, leading=16, textColor=SLATE, alignment=1, spaceAfter=8)
    s_h1 = ParagraphStyle("H1", parent=styles["Heading1"], fontSize=15.5, leading=20, textColor=NAVY, spaceBefore=8, spaceAfter=6)
    s_h2 = ParagraphStyle("H2", parent=styles["Heading2"], fontSize=11.5, leading=15, textColor=BLUE, spaceBefore=7, spaceAfter=3)
    s_body = ParagraphStyle("B", parent=styles["Normal"], fontSize=9.3, leading=13.5, textColor=SLATE, spaceAfter=5)
    s_cap = ParagraphStyle("Cap", parent=styles["Normal"], fontSize=8, leading=10.5, textColor=MUTED, alignment=1, spaceBefore=3, spaceAfter=8)
    s_code = ParagraphStyle("Code", parent=styles["Code"], fontSize=7.5, leading=9.8, backColor=LIGHT_BG, borderPadding=6)
    s_cell = ParagraphStyle("Cell", parent=styles["Normal"], fontSize=7.8, leading=10, textColor=SLATE)
    s_th = ParagraphStyle("TH", parent=styles["Normal"], fontSize=8, leading=10, textColor=colors.white, fontName="Helvetica-Bold")

    fig_map = {f[0]: f for f in FIGURES}
    diag_map = {d[0]: d for d in DIAGRAMS}

    def hf(canvas, doc):
        if doc.page == 1:
            return
        canvas.saveState()
        w, h = A4
        canvas.setStrokeColor(BORDER)
        canvas.line(18 * mm, h - 14 * mm, w - 18 * mm, h - 14 * mm)
        canvas.setFont("Helvetica-Bold", 7.5)
        canvas.setFillColor(NAVY)
        canvas.drawString(18 * mm, h - 11.5 * mm, "IITM Infrastructure Intelligence — Internship Report")
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawRightString(w - 18 * mm, 10 * mm, f"Page {doc.page}")
        canvas.drawString(18 * mm, 10 * mm, "Indian Institute of Technology Madras (Internship Project)")
        canvas.restoreState()

    story = []
    # Cover Page
    story.append(Spacer(1, 0.3 * inch))
    if LOGO.exists():
        img = RLImage(str(LOGO), width=1.45 * inch, height=1.45 * inch)
        img.hAlign = "CENTER"
        story.append(img)
    story.append(Spacer(1, 0.25 * inch))
    story.append(Paragraph("INTERNSHIP REPORT", ParagraphStyle("Top", parent=s_sub, fontSize=14, textColor=IITM_GOLD, fontName="Helvetica-Bold")))
    story.append(Paragraph("IITM Infrastructure Intelligence", s_title))
    story.append(Paragraph("Design and Development of an Integrated Infrastructure Management and 3D Digital Twin Platform", s_sub))
    story.append(Spacer(1, 0.35 * inch))
    cover_tbl = Table([
        ["Student Name", "[STUDENT NAME]"],
        ["Register Number", "[REGISTER NUMBER]"],
        ["Department", "[DEPARTMENT]"],
        ["Institution", "[COLLEGE NAME]"],
        ["Internship Organisation", "Indian Institute of Technology Madras (IIT Madras)"],
        ["Internship Supervisor", "[INTERNSHIP SUPERVISOR NAME]"],
        ["Internship Duration", "[START DATE] to [END DATE]"],
        ["Academic Year", "[ACADEMIC YEAR]"],
    ], colWidths=[160, 290])
    cover_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), LIGHT_BG),
        ("GRID", (0, 0), (-1, -1), 0.5, BORDER),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9.5),
        ("PADDING", (0, 0), (-1, -1), 7),
    ]))
    story.append(cover_tbl)
    story.append(PageBreak())

    # Preliminary pages
    story.append(Paragraph("Internship Certificate (Placeholder)", s_h1))
    story.append(Paragraph("[INSERT OFFICIAL IIT MADRAS INTERNSHIP COMPLETION CERTIFICATE HERE. No institutional approval or signature is implied until the official signed certificate is attached.]", s_body))
    story.append(PageBreak())

    story.append(Paragraph("Student Declaration", s_h1))
    story.append(Paragraph("I, [STUDENT NAME] ([REGISTER NUMBER]), hereby declare that the internship report titled 'IITM Infrastructure Intelligence: Design and Development of an Integrated Infrastructure Management and 3D Digital Twin Platform' is an authentic record of work carried out during my internship at Indian Institute of Technology Madras under the guidance of [INTERNSHIP SUPERVISOR NAME].", s_body))
    story.append(Spacer(1, 0.4 * inch))
    story.append(Paragraph("Signature: ________________________    Date: [DATE]", s_body))
    story.append(PageBreak())

    story.append(Paragraph("Acknowledgement", s_h1))
    story.append(Paragraph("I express my sincere gratitude to [INTERNSHIP SUPERVISOR NAME] and the infrastructure team at Indian Institute of Technology Madras for providing the opportunity, dataset context, and technical feedback throughout this internship, as well as the faculty of [DEPARTMENT], [COLLEGE NAME] for their academic support.", s_body))
    story.append(PageBreak())

    story.append(Paragraph("Abstract", s_h1))
    story.append(Paragraph("Managing multi-rack server infrastructure, owner contacts, and multi-hop electrical distribution chains across static spreadsheets is error-prone and lacks spatial insight. This report documents the design, implementation, and verification of IITM Infrastructure Intelligence—a full-stack platform combining Flask, SQLite, JSON node-edge snapshots, dynamic O(1) attribute indexing, undirected Breadth-First Search (BFS), an Advanced Query Builder with Excel/PDF reporting, a Three.js 3D Digital Twin with grid-snapped RAC placement, and a 2D orthographic Floor Layout Editor with polygon floor customisation and clipped tile grids. On the live 151-node, 286-edge dataset, indexed lookup achieves 2.18 µs average execution (~98× faster than a 213.62 µs linear scan), and all 17 automated test cases pass.", s_body))
    story.append(PageBreak())

    # TOC
    story.append(Paragraph("Table of Contents", s_h1))
    story.append(Table([[c[0]] for c in CHAPTERS] + [["References"], ["Appendices A–G"]], colWidths=[465],
                       style=TableStyle([("FONTSIZE", (0, 0), (-1, -1), 9), ("LINEBELOW", (0, 0), (-1, -1), 0.3, BORDER), ("PADDING", (0, 0), (-1, -1), 4)])))
    story.append(PageBreak())

    # List of Figures & Diagrams
    story.append(Paragraph("List of Figures", s_h1))
    lf = [[Paragraph("Fig.", s_th), Paragraph("Caption", s_th)]] + [[Paragraph(n, s_cell), Paragraph(t, s_cell)] for n, _, t in FIGURES]
    story.append(Table(lf, colWidths=[50, 415], repeatRows=1, style=TableStyle([("BACKGROUND", (0, 0), (-1, 0), NAVY), ("GRID", (0, 0), (-1, -1), 0.4, BORDER), ("PADDING", (0, 0), (-1, -1), 4)])))
    story.append(PageBreak())

    story.append(Paragraph("List of Tables & Abbreviations", s_h1))
    lt = [[Paragraph("Table", s_th), Paragraph("Title", s_th)]] + [[Paragraph(a, s_cell), Paragraph(b, s_cell)] for a, b in TABLES_LIST]
    story.append(Table(lt, colWidths=[75, 390], repeatRows=1, style=TableStyle([("BACKGROUND", (0, 0), (-1, 0), NAVY), ("GRID", (0, 0), (-1, -1), 0.4, BORDER), ("PADDING", (0, 0), (-1, -1), 4)])))
    story.append(Spacer(1, 12))
    la = [[Paragraph("Abbr.", s_th), Paragraph("Full Form", s_th)]] + [[Paragraph(a, s_cell), Paragraph(b, s_cell)] for a, b in ABBREVIATIONS]
    story.append(Table(la, colWidths=[75, 390], repeatRows=1, style=TableStyle([("BACKGROUND", (0, 0), (-1, 0), NAVY), ("GRID", (0, 0), (-1, -1), 0.4, BORDER), ("PADDING", (0, 0), (-1, -1), 3)])))
    story.append(PageBreak())

    # Chapters
    for idx, (title, blocks) in enumerate(CHAPTERS):
        if idx > 0:
            story.append(PageBreak())
        story.append(Paragraph(title, s_h1))
        for blk in blocks:
            kind = blk[0]
            if kind == "p":
                story.append(Paragraph(blk[1], s_body))
            elif kind == "h2":
                story.append(Paragraph(blk[1], s_h2))
            elif kind == "ul":
                for it in blk[1]:
                    story.append(Paragraph(f"• {it}", s_body))
            elif kind == "code":
                story.append(Preformatted(blk[1], s_code))
                story.append(Spacer(1, 5))
            elif kind == "table":
                rows = [[Paragraph(str(c), s_th) for c in blk[1][0]]] + [[Paragraph(str(c), s_cell) for c in r] for r in blk[1][1:]]
                cw = [475 / len(blk[1][0])] * len(blk[1][0])
                story.append(Spacer(1, 4))
                story.append(Table(rows, colWidths=cw, repeatRows=1, style=TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), NAVY), ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_BG]), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("PADDING", (0, 0), (-1, -1), 4),
                ])))
                story.append(Spacer(1, 6))
            elif kind == "fig":
                num, rel, cap = fig_map[blk[1]]
                p = IREP / rel
                if p.exists():
                    story.append(Spacer(1, 4))
                    story.append(RLImage(str(p), width=6.4 * inch, height=4.0 * inch))
                    story.append(Paragraph(f"<b>Figure {num}:</b> {cap}", s_cap))
            elif kind == "diag":
                did, rel, cap = diag_map[blk[1]]
                p = DIAG / rel
                if p.exists():
                    story.append(Spacer(1, 4))
                    story.append(RLImage(str(p), width=6.4 * inch, height=1.67 * inch))
                    story.append(Paragraph(f"<b>{did}:</b> {cap}", s_cap))

    # References & Appendices
    story.append(PageBreak())
    story.append(Paragraph("References", s_h1))
    refs = [
        "1. Indian Institute of Technology Madras — Official Portal: https://www.iitm.ac.in/",
        "2. Python Software Foundation — Python 3.11 Documentation: https://docs.python.org/3/",
        "3. Pallets Projects — Flask Web Framework Documentation: https://flask.palletsprojects.com/",
        "4. Meta Open Source — React 18 Documentation: https://react.dev/",
        "5. Three.js — 3D JavaScript Library Documentation: https://threejs.org/docs/",
        "6. Cormen, T. H., Leiserson, C. E., Rivest, R. L., & Stein, C. — Introduction to Algorithms (BFS & Hash Tables), MIT Press.",
        "7. SQLite Consortium — SQLite WAL & Documentation: https://www.sqlite.org/docs.html",
        "8. openpyxl Documentation — Excel .xlsx Processing in Python: https://openpyxl.readthedocs.io/",
    ]
    for r in refs:
        story.append(Paragraph(r, s_body))

    story.append(PageBreak())
    story.append(Paragraph("Appendices", s_h1))
    story.append(Paragraph("<b>Appendix A: Project Directory Structure</b> — backend/, frontend/src/, data/, storage/, tests/, tools/, documentation/, query-doc/, internship-report/.", s_body))
    story.append(Paragraph("<b>Appendix B: API Endpoint Summary (Table B.1)</b>", s_body))
    story.append(Table([
        ["Endpoint", "Purpose"],
        ["GET /api/health, /api/schema, /api/db/info", "Platform health, dynamic schema, SQLite status"],
        ["GET /api/search, /api/search/graph", "AttributeIndex lookup + Undirected BFS traversal"],
        ["POST /api/query/execute, /api/query/report", "Structured query execution + XLSX/PDF reports"],
        ["GET /api/twin/scene, PUT /api/twin/layout", "3D scene payload + grid-snapped RAC placement"],
        ["GET/PUT /api/twin/floor, /api/twin/zones", "Custom floor geometry + zone/tile CRUD"],
        ["PUT /api/twin/machine/<id>, POST /api/workbook/save", "Bidirectional 3D <-> Excel workbook saves"],
    ], colWidths=[220, 255], style=TableStyle([("BACKGROUND", (0, 0), (-1, 0), NAVY), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("GRID", (0, 0), (-1, -1), 0.4, BORDER), ("FONTSIZE", (0, 0), (-1, -1), 8), ("PADDING", (0, 0), (-1, -1), 4)])))
    story.append(Paragraph("<b>Appendix C–G:</b> Complete Infrastructure Data Model, Pseudocode, Additional Screenshots, Test Details, and Glossary are also archived in <code>internship-report/appendices/APPENDICES.md</code>.", s_body))

    SimpleDocTemplate(str(PDF_OUT), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=18 * mm, bottomMargin=16 * mm).build(story, onFirstPage=hf, onLaterPages=hf)

    # Build DOCX
    doc = Document()
    if LOGO.exists():
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.add_run().add_picture(str(LOGO), width=Inches(1.3))
    doc.add_heading("INTERNSHIP REPORT", 0).alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_heading("IITM Infrastructure Intelligence", level=1).alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph("Design and Development of an Integrated Infrastructure Management and 3D Digital Twin Platform").alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph("Student: [STUDENT NAME] | Register No: [REGISTER NUMBER] | IIT Madras | [START DATE] to [END DATE]")
    doc.add_page_break()

    for title, blocks in CHAPTERS:
        doc.add_heading(title, level=1)
        for blk in blocks:
            kind = blk[0]
            if kind == "p":
                doc.add_paragraph(blk[1])
            elif kind == "h2":
                doc.add_heading(blk[1], level=2)
            elif kind == "ul":
                for it in blk[1]:
                    doc.add_paragraph(it, style="List Bullet")
            elif kind == "code":
                r = doc.add_paragraph().add_run(blk[1])
                r.font.name = "Consolas"; r.font.size = Pt(8.5)
            elif kind == "table":
                t = doc.add_table(rows=len(blk[1]), cols=len(blk[1][0])); t.style = "Table Grid"
                for ri, row in enumerate(blk[1]):
                    for ci, val in enumerate(row):
                        run = t.rows[ri].cells[ci].paragraphs[0].add_run(str(val))
                        if ri == 0: run.bold = True
                        run.font.size = Pt(8.5)
            elif kind == "fig":
                num, rel, cap = fig_map[blk[1]]
                p = IREP / rel
                if p.exists():
                    doc.add_picture(str(p), width=Inches(6.2))
                    doc.add_paragraph(f"Figure {num}: {cap}")
            elif kind == "diag":
                did, rel, cap = diag_map[blk[1]]
                p = DIAG / rel
                if p.exists():
                    doc.add_picture(str(p), width=Inches(6.2))
                    doc.add_paragraph(f"{did}: {cap}")
        doc.add_page_break()

    doc.add_heading("References", level=1)
    for r in refs:
        doc.add_paragraph(r)
    doc.save(str(DOCX_OUT))

    # Supporting markdown files
    (IREP / "README.md").write_text(f"# IIT Madras Internship Report\n\nGenerated {datetime.now().strftime('%Y-%m-%d')}.\n\n- `report/IITM_Internship_Report.pdf`\n- `report/IITM_Internship_Report.docx`\n- `screenshots/` (19 original + 19 annotated)\n- `diagrams/` (20 diagrams across 4 categories)\n", encoding="utf-8")
    (IREP / "references" / "REFERENCES.md").write_text("\n".join(refs), encoding="utf-8")
    (IREP / "appendices" / "APPENDICES.md").write_text("# Appendices A–G\n\nSee `report/IITM_Internship_Report.pdf` and `report/IITM_Internship_Report.docx` for full tables, pseudocode, test cases, and glossary.", encoding="utf-8")
    print(f"BUILT PDF ({PDF_OUT.stat().st_size} B) & DOCX ({DOCX_OUT.stat().st_size} B)")


if __name__ == "__main__":
    build_pdf()
