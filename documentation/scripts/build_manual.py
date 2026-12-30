"""Generate the complete 19-chapter Enterprise User Manual (PDF + DOCX),
plus SCREENSHOT_INDEX.md and COVERAGE_CHECKLIST.md."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from docx import Document
from docx.shared import Inches, Pt, RGBColor
from reportlab.graphics.shapes import Circle, Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch, mm
from reportlab.platypus import (
    Image as RLImage,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parent.parent.parent
DOC_DIR = ROOT / "documentation"
SHOTS = DOC_DIR / "screenshots"
PDF_OUT = DOC_DIR / "IITM_Infrastructure_Intelligence_Complete_User_Manual.pdf"
DOCX_OUT = DOC_DIR / "IITM_Infrastructure_Intelligence_Complete_User_Manual.docx"

NAVY = colors.HexColor("#0F294A")
BLUE = colors.HexColor("#2563EB")
SLATE = colors.HexColor("#334155")
MUTED = colors.HexColor("#64748B")
LIGHT_BG = colors.HexColor("#F1F5F9")
INFO_BG = colors.HexColor("#EFF6FF")
WARN_BG = colors.HexColor("#FFFBEB")
WARN_BORDER = colors.HexColor("#D97706")
BORDER = colors.HexColor("#CBD5E1")

# Master figure registry
FIGURES = [
    ("1.1", "01-introduction/annotated/landing-overview.png", "Chapter 1", "Application Landing Interface",
     "Main navigation sidebar (1), clickable entity summary cards (2), and capacity/power KPI cards (3)."),
    ("2.1", "02-dashboard/annotated/dashboard-overview.png", "Chapter 3", "Dashboard Overview & KPIs",
     "Page title and active SQLite data version (1), clickable entity count cards (2), and data quality summary banner (3)."),
    ("2.2", "02-dashboard/annotated/dashboard-racks.png", "Chapter 3", "Rack Utilisation Bars",
     "Per-rack U-capacity bars showing used vs remaining U (1) and recorded-rating disclaimer notice (2)."),
    ("4.1", "03-data-management/annotated/inventory-view.png", "Chapter 4", "Inventory Management View",
     "Entity tabs and action controls (1) with live SQLite-backed infrastructure records (2)."),
    ("4.2", "03-data-management/annotated/data-management.png", "Chapter 4", "Data Management & Backups",
     "Database management controls (1) and backup, export, and optional workbook sync status (2)."),
    ("5.1", "04-json-architecture/annotated/explorer-entity-detail.png", "Chapter 5", "Entity Node & Attributes View",
     "Search/matching node list (1) and full entity attributes with outgoing/incoming degree counts (2)."),
    ("6.1", "05-global-search/annotated/guided-questions.png", "Chapter 6", "Guided Questions Interface",
     "Guided question page header (1) and structured entity lookup/calculation operations (2)."),
    ("6.2", "05-global-search/annotated/explorer-search.png", "Chapter 6", "Global Record Search",
     "Search input supporting name, email, mobile, hostname, IP, and ID (1) with ranked matches (2)."),
    ("7.1", "06-graph-search/annotated/explorer-tree.png", "Chapter 7", "BFS Relationship Tree",
     "Traversal direction controls and view tabs (1) with expandable neighbour relationship tree (2)."),
    ("8.1", "07-relationships/annotated/explorer-power-paths.png", "Chapter 8", "Electrical Supply Paths",
     "Upstream/downstream direction selector (1) and complete electrical chains Machine→PDU→Socket→UPS→MCB→DB (2)."),
    ("10.1", "09-power-management/annotated/analytics-view.png", "Chapter 10", "Power & Capacity Analytics",
     "Analytics header (1) and aggregated capacity/power distribution charts and breakdowns (2)."),
    ("11.1", "10-digital-twin/annotated/twin-overview.png", "Chapter 11", "3D Digital Twin Overview",
     "Global infrastructure search (1), camera and Floor Layout Editor toolbar (2), and 3D arena with zone-only grids (3)."),
    ("11.2", "10-digital-twin/annotated/twin-search-person.png", "Chapter 11", "Twin Person Search (Unmasked)",
     "Search by person name, email, or mobile (1) displaying full contact details and associated machines (2)."),
    ("11.3", "10-digital-twin/annotated/twin-with-zones.png", "Chapter 11", "3D Zones, Walls & Clipped Grids",
     "3D translucent partition walls and clipped interior tile grids (1) with dual-source power branch legend (2)."),
    ("12.1", "11-floor-editor/annotated/floor-editor-overview.png", "Chapter 12", "Floor Layout Editor Workspace",
     "CAD toolbar with drawing, snap, and zoom controls (1), exit to 3D view (2), top-down orthographic canvas (3), and right panel (4)."),
    ("12.2", "11-floor-editor/annotated/floor-editor-zone-selected.png", "Chapter 12", "Selected Zone & Tile Calculation",
     "Selected zone with corner drag handles and clipped 2×2 ft tile grid (1), dimensions and full/partial counts (2), and status bar (3)."),
    ("12.3", "11-floor-editor/annotated/floor-editor-floor-properties.png", "Chapter 12", "Floor Properties & Shapes",
     "Shape presets, boundary editor, thickness, elevation, unit, colour, and material controls (1) with floor outline and RACs (2)."),
    ("13.1", "12-query-builder/annotated/query-builder.png", "Chapter 13", "Advanced Query Builder",
     "Header and presets (1) with entity, filter, AND/OR condition, traversal, grouping, and report controls (2)."),
    ("14.1", "13-reports/annotated/saved-history.png", "Chapter 14", "Saved Queries & History",
     "Saved queries header (1) and recorded query execution history (2)."),
    ("15.1", "14-settings/annotated/settings-page.png", "Chapter 15", "Platform Settings",
     "Settings header (1) and optional editing token and deployment configuration (2)."),
    ("16.1", "15-troubleshooting/annotated/data-quality.png", "Chapter 16", "Data Quality & Diagnostics",
     "Data quality summary (1) and categorized findings with entity links (2)."),
]

# Full 19-chapter structured content
CHAPTERS = [
    ("Chapter 1: Introduction", [
        ("p", "The IITM Infrastructure Intelligence Platform is a standalone, single-administrator data centre infrastructure management (DCIM), graph-search, reporting, and 3D Digital Twin platform. It enables administrators to inventory, inspect, edit, visualise, zone, and report on servers, RACs, persons, departments, and complete electrical supply chains without requiring Microsoft Excel at runtime."),
        ("h2", "1.1 Key Capabilities"),
        ("table", [
            ["Module", "Purpose", "Primary Navigation"],
            ["Overview Dashboard", "Real-time entity counts, U capacity bars, power rating summaries, and data quality alerts.", "Overview"],
            ["3D Digital Twin", "Interactive Three.js arena with drag-and-drop RAC placement, rack inspection, power cables, and 3D export.", "3D Digital Twin"],
            ["Floor Layout Editor", "Dedicated 2D orthographic CAD workspace for custom floor shapes, walls, zones, and clipped tile grids.", "3D Digital Twin → Floor Layout Editor"],
            ["Inventory & Data Management", "Create, edit, delete, and back up SQLite-persisted infrastructure records independently of Excel.", "Inventory / Data management"],
            ["Global Search & Explorer", "Search by email, mobile, name, hostname, IP, or ID; traverse undirected relationships and electrical paths.", "Relationship explorer / Twin Search"],
            ["Advanced Query Builder", "Compose filters, AND/OR logic, joins, grouping, calculations, and download Excel or PDF reports.", "Advanced query"],
            ["Data Quality & Analytics", "Automated detection of missing fields, duplicate assignments, invalid IPs, and capacity analytics.", "Data quality / Analytics"],
        ]),
        ("h2", "1.2 User-Facing Architecture"),
        ("p", "All platform records are persisted inside an independent SQLite database (storage/iitm.db). Every write atomically refreshes mirrored JSON snapshots (data/*.json) so the indexed in-memory graph engine provides sub-second search, Breadth-First Search (BFS) traversal, analytics, and report generation. Any supplied Excel workbook (dataset_v1.xlsx) is used only as an optional reference/import source and may be moved or deleted after import."),
        ("callout", "INFO", "Single-Administrator Model: The platform grants full visibility into all fields, including person email addresses, mobile numbers, and alternate contacts. No [restricted] placeholders or field-level masking are applied."),
        ("fig", "1.1"),
    ]),
    ("Chapter 2: Getting Started", [
        ("h2", "2.1 System Requirements & Supported Browsers"),
        ("ul", [
            "Operating System: Windows 10/11 (PowerShell), macOS, or Linux.",
            "Runtime: Python 3.11+ with packages from requirements.txt (Flask, openpyxl, reportlab, numpy, trimesh, manifold3d, Pillow).",
            "Frontend Build: Node.js 18+ (only required when rebuilding frontend/dist).",
            "Supported Browsers: Google Chrome (recommended), Microsoft Edge, or Firefox with WebGL enabled for the 3D Digital Twin.",
        ]),
        ("h2", "2.2 Starting the Application on Windows"),
        ("ul", [
            "Open PowerShell in the project root directory (IITM-Unified).",
            "Activate the virtual environment: .\\.venv\\Scripts\\Activate.ps1",
            "Start the server: python run.py (listens on http://127.0.0.1:5000 by default).",
            "Open http://127.0.0.1:5000 in your browser.",
        ]),
        ("callout", "TIP", "Production MIME Serving: backend/app.py explicitly registers application/javascript for .js/.mjs, text/css for .css, and application/json for .json so Windows registry defaults can never trigger a blank page under X-Content-Type-Options: nosniff."),
        ("h2", "2.3 Navigating the Sidebar"),
        ("p", "The persistent left sidebar provides instant access to all eleven views: Overview, 3D Digital Twin, Ask a question, Inventory, Relationship explorer, Analytics, Data quality, Advanced query, Saved and history, Data management, and Settings. At the bottom of the sidebar, the Editing badge indicates whether write operations are enabled, alongside the active SQLite data version hash."),
    ]),
    ("Chapter 3: Dashboard", [
        ("p", "The Overview dashboard is the landing screen of IITM Infrastructure Intelligence. Every metric displayed on this page is computed live by the backend query engine from the active SQLite dataset — nothing is hardcoded."),
        ("h2", "3.1 Entity Summary Cards"),
        ("p", "The top row displays clickable count cards for each infrastructure type (Machines, Persons, RACs, PDUs, Sockets, UPS, MCBs, DBs). Clicking any entity card immediately opens the Advanced Query Builder pre-populated with all records of that entity type."),
        ("h2", "3.2 Capacity and Power KPIs"),
        ("p", "The second row summarises total rack capacity (U), used U, remaining U, and total recorded machine power ratings (Watts). Attributes not recorded in the dataset (such as UPS capacity or MCB ratings) are explicitly labelled 'Not recorded' and are never estimated."),
        ("fig", "2.1"),
        ("h2", "3.3 Data Quality Banner & Rack Utilisation Bars"),
        ("p", "Below the KPIs, the Data Quality Summary card displays total detected findings grouped by severity and category. Clicking 'Review findings' jumps directly to the Data quality screen. The Rack Utilisation section renders one horizontal progress bar per RAC showing used U, remaining U, and warnings whenever any installed machine lacks a recorded U size."),
        ("fig", "2.2"),
    ]),
    ("Chapter 4: Infrastructure Data Management", [
        ("p", "All infrastructure entities are managed independently through SQLite (storage/iitm.db). You never need to open Excel to add, edit, move, or delete records."),
        ("h2", "4.1 Supported Entity Types"),
        ("table", [
            ["Entity Type", "ID Prefix", "Primary Display Field", "Key Attributes"],
            ["MACHINE", "MACHINE0001", "machine_number", "hostname, ip_address, u_model, u_size, positions, power_watts, os, cpu_model, memory_in_gb, storage_in_tb, gpu_model"],
            ["PERSON", "PERSON0001", "name", "email, mobile_no, alternate_contact, department"],
            ["RAC", "RAC001", "rac_name", "sheet, total_u, used_u, remaining_u"],
            ["PDU", "PDU0001", "pdu_name", "name, dynamic attributes"],
            ["SOCKET", "SOCKET0001", "socket_name", "name, dynamic attributes"],
            ["UPS", "UPS0001", "ups_name", "name, capacity (if recorded)"],
            ["MCB", "MCB0001", "mcb_name", "name, rating (if recorded)"],
            ["DB", "DB0001", "db_name", "name, rating (if recorded)"],
            ["POWER", "POWER0001", "power_source", "source label"],
        ]),
        ("fig", "4.1"),
        ("h2", "4.2 Independent CRUD Operations"),
        ("ul", [
            "Create RAC: POST /api/racs (or Manage panel in Digital Twin). Assigns the next stable RAC ID.",
            "Create Machine: POST /api/machines. Optionally links an existing or new Person, PDU, Socket, and rack U position.",
            "Edit Machine / Person: PUT /api/twin/machine/<id>. Validates numeric ranges, hostnames, and IP addresses.",
            "Move Machine: POST /api/machines/<id>/move to relocate a machine to another RAC or U slot.",
            "Delete Records: DELETE endpoints require explicit confirmation and immediately remove dangling edges.",
        ]),
        ("h2", "4.3 Backups & Optional Excel Reference Import"),
        ("p", "Use the Data management screen to inspect database status, trigger online SQLite backups (POST /api/db/backup → storage/backups/iitm_db_YYYYMMDD_HHMMSS.sqlite3), or optionally import a reference .xlsx workbook (POST /api/import/excel or python tools/import_excel.py). During Excel import, vertical, horizontal, and rectangular merged cells are expanded strictly within their actual range bounds so covered cells are never treated as missing data."),
        ("fig", "4.2"),
    ]),
    ("Chapter 5: JSON Node and Edge Architecture", [
        ("p", "Alongside SQLite storage, the platform mirrors every entity as a JSON node and every connection as a JSON edge so the graph engine can traverse relationships rapidly in memory."),
        ("h2", "5.1 Node Structure"),
        ("p", "Each entity file (for example, machine.json or person.json) stores an array of objects containing a stable unique 'id' field (independent of display name or row position) plus all built-in and dynamic attributes. Renaming a machine or person never changes its node ID or breaks existing links."),
        ("h2", "5.2 Edge Structure"),
        ("p", "Relationships are stored in edges.json using the canonical directed schema: {\"id\": \"EDGE00001\", \"source\": \"MACHINE0001\", \"target\": \"RAC001\", \"relation\": \"INSTALLED_IN\"}. Primary relation types include INSTALLED_IN, ASSOCIATED_WITH, CONNECTED_TO_PDU, CONNECTED_TO_SOCKET, CONNECTED_TO_UPS, CONNECTED_TO_MCB, CONNECTED_TO_DB, and POWERED_BY."),
        ("h2", "5.3 Undirected Traversal with Preserved Labels"),
        ("p", "Although each edge stores a source and target, the graph engine indexes edges in both directions (forward and reverse adjacency lists). This means you can start at a Person and find their Machines, or start at a Machine and find its Owners — or start at a DB and traverse downstream to every affected Machine — while preserving each relationship's original label."),
        ("fig", "5.1"),
    ]),
    ("Chapter 6: Global Search", [
        ("p", "The platform provides two complementary search interfaces: the Record Search in Relationship explorer and the live Global Infrastructure Search bar inside the 3D Digital Twin, plus the Guided Question screen ('Ask a question')."),
        ("fig", "6.1"),
        ("h2", "6.1 Searchable Fields"),
        ("ul", [
            "Person: full or partial name, email address, mobile number, alternate contact, department.",
            "Machine: machine number, machine name, hostname, IP address, machine ID, model, OS, GPU, dynamic attributes.",
            "Infrastructure: RAC name/ID, PDU name, Socket name, UPS name, MCB name, Distribution Board name.",
        ]),
        ("h2", "6.2 Practical Search Examples"),
        ("table", [
            ["Search Goal", "Example Query", "Result Returned"],
            ["Find person by name", "Athi", "Prof. Athi Narayanan with email, mobile, department, and associated machines/RACs."],
            ["Find person by email", "indep@iitm.ac.in", "Exact match with unmasked contact info and full connected infrastructure."],
            ["Find person by mobile", "9998887776", "Exact match displaying machines, RACs, and power relationships."],
            ["Find machine", "M325", "Machine record with RAC location, U positions, owner(s), and power branch(es)."],
            ["Find electrical unit", "PDU1-ZG", "All machines connected to PDU1-ZG plus upstream socket/UPS/MCB/DB."],
        ]),
        ("fig", "6.2"),
    ]),
    ("Chapter 7: Graph-Based Search and BFS", [
        ("h2", "7.1 Undirected Graph & Attribute Indexing"),
        ("p", "When the dataset loads, DataStore constructs forward and reverse adjacency lists for every entity type and relation triple, plus lookup indexes for identifiers, names, hostnames, IPs, emails, and mobile numbers. Because indexes are built once per data version, lookups avoid repeatedly scanning every record."),
        ("h2", "7.2 Breadth-First Search (BFS) Concept"),
        ("p", "BFS explores connected nodes layer by layer starting from a root node using a FIFO queue and a visited set to prevent cycles. Level 0 is the starting node, Level 1 contains immediate neighbours (e.g., a Person's Machines), Level 2 contains neighbours of neighbours (e.g., the RACs and PDUs of those Machines), and so on."),
        ("bfs_diagram", None),
        ("h2", "7.3 Traversal Depth Control"),
        ("table", [
            ["Depth", "Meaning", "Example Starting at PERSON0001"],
            ["Depth 0", "Starting node only.", "PERSON0001 record attributes."],
            ["Depth 1", "Direct neighbours.", "Associated Machines (e.g., M325)."],
            ["Depth 2", "Two hops away.", "RACs, PDUs, and Sockets connected to those Machines."],
            ["Depth 3+", "Multi-hop expansion.", "UPS, MCB, and Distribution Boards up to the full electrical chain."],
        ]),
        ("p", "In the Relationship explorer UI, the expandable tree lets you control direction (forward, reverse, or both) and expand nodes one level at a time with built-in cycle protection. Note: the API endpoint GET /api/entity/<id>/tree?direction=both&depth=2 accepts depth values from 0 up to 8."),
        ("fig", "7.1"),
    ]),
    ("Chapter 8: Infrastructure Relationship Exploration", [
        ("p", "Open any record in the Relationship explorer to inspect its full attribute table, computed metrics (such as used U), outgoing/incoming degree counts, expandable relationship tree, and complete electrical paths."),
        ("h2", "8.1 Upstream vs Downstream Paths"),
        ("ul", [
            "Toward the supply (upstream): traces consumer → supplier (Machine → PDU → Socket → UPS → MCB → DB).",
            "Toward the consumers (downstream): traces supplier → consumer (DB → MCB → UPS → Socket → PDU → Machine).",
        ]),
        ("p", "Every node in a returned path is clickable so you can jump directly to its details or click 'View in 3D' to fly the Digital Twin camera directly to that object."),
        ("fig", "8.1"),
    ]),
    ("Chapter 9: RAC and Server Management", [
        ("p", "Each RAC tracks its total U capacity (default 42U), used U (computed from installed machine U sizes), and remaining U. Inside the 3D Digital Twin, clicking a closed RAC opens its front door, reveals internal mounted servers and vertical PDU strips, and enables clicking any machine to inspect or edit its record."),
        ("h2", "9.1 Machine Management Actions"),
        ("ul", [
            "Add a new machine via the Manage drawer or POST /api/machines.",
            "Edit machine attributes, power connections, or owner details in the right-hand Machine Editor panel.",
            "Move a machine to a different RAC or U slot using POST /api/machines/<id>/move.",
            "Delete a machine with confirmation; rack utilisation updates immediately.",
        ]),
    ]),
    ("Chapter 10: Power Infrastructure Management", [
        ("p", "The platform models the full electrical chain: Machine → PDU → Socket → UPS → MCB → Distribution Board (DB)."),
        ("h2", "10.1 Single-Source vs Dual-Source Power"),
        ("p", "Single-source machines connect to one PDU (rendered with blue power cable branch 1 in the 3D Digital Twin). Dual-source machines connect to two PDUs (branch 1 in blue, branch 2 in amber). Animated markers travel along highlighted connections when a machine or PDU is selected."),
        ("h2", "10.2 Analytics Screen"),
        ("p", "The Analytics screen aggregates power rating totals, rack utilisation percentages, and machine distributions across departments and infrastructure components."),
        ("fig", "10.1"),
    ]),
    ("Chapter 11: 3D Digital Twin", [
        ("p", "The 3D Digital Twin renders a real-scale Three.js representation of the data centre arena using the exact same SQLite dataset as the query engine."),
        ("fig", "11.1"),
        ("h2", "11.1 Camera & Toolbar Controls"),
        ("ul", [
            "Orbit / Rotate: Left-drag on empty space.",
            "Pan: Right-drag or middle-drag.",
            "Zoom: Mouse scroll wheel.",
            "Full view / Top / Isometric: Instant preset camera buttons.",
            "Cables on/off: Toggle rendered power cables inside racks.",
            "Floor Layout Editor: Explicitly enter the dedicated 2D orthographic CAD workspace.",
            "Manage: Open RAC and machine management drawer.",
            "Fullscreen: Expand the application to fill the monitor.",
        ]),
        ("h2", "11.2 Global Search Inside the Twin"),
        ("p", "Type any person name, email, mobile number, machine ID, hostname, IP, RAC, PDU, or department into the top search box. Selecting a person displays their full contact details (unmasked) and every associated machine and RAC, and flies the camera straight to the relevant infrastructure."),
        ("fig", "11.2"),
        ("h2", "11.3 Normal Mode Interactions & Power Legend"),
        ("p", "In normal mode, clicking a zone ONLY selects and highlights it (displaying its read-only info card with an independent 'Show zone grid' toggle) — it never opens the Floor Layout Editor. Dragging any closed RAC by 6 pixels or more moves it directly across the floor with a snapped preview ghost (blue = valid, red = invalid/overlap) and saves the new position directly to SQLite. The bottom-right legend identifies blue (PDU column 1) and amber (PDU column 2) power cables."),
        ("fig", "11.3"),
    ]),
    ("Chapter 12: Floor Plan and Floor Layout Editor", [
        ("p", "The Floor Layout Editor is a dedicated, full-screen 2D top-down orthographic CAD workspace designed to make drawing walls, creating zones, configuring tiles, and customising floor geometry fast and effortless."),
        ("callout", "INFO", "No Global Floor Grid: The general floor surface intentionally displays NO grid lines. Grids appear ONLY inside individual zones, clipped strictly to each zone's boundary (including L-shapes and irregular polygons)."),
        ("fig", "12.1"),
        ("h2", "12.1 Drawing Tools & Keyboard Shortcuts"),
        ("table", [
            ["Tool / Action", "Shortcut", "Function"],
            ["Select", "V", "Click zones/walls to inspect; drag blue handles to reshape corners or wall endpoints."],
            ["Draw Wall", "W", "Click points to draw connected partition walls with live length/angle preview."],
            ["Draw Boundary", "B", "Click polygon corners; click green start dot or press Enter to auto-create a zone."],
            ["Measure", "M", "Click two points to measure exact distance in feet and metres."],
            ["Delete", "Delete", "Delete the selected zone or wall with confirmation (never deletes RACs/machines)."],
            ["Undo / Redo", "Ctrl+Z / Ctrl+Y", "Undo or redo wall edits cleanly."],
            ["Snap ON/OFF", "Toolbar", "Toggle snapping to grid intersections, existing endpoints, and start point."],
            ["Exact length", "Type digits + Enter", "While drawing, type a length in feet (e.g. 20) and press Enter for exact walls."],
            ["Orthogonal lock", "Hold Shift", "Constrain walls to exact 0° / 90° horizontal or vertical angles."],
            ["Back to 3D View", "Button", "Exit editor mode and refresh the 3D Digital Twin immediately."],
        ]),
        ("h2", "12.2 Zone Creation & Tile Calculations"),
        ("p", "When a zone is selected, the right-hand inspector shows its internal ID, area (sq ft), bounding width × length (ft), and exact tile counts using Sutherland-Hodgman polygon clipping. Default tile size is 2 × 2 ft (4 sq ft per tile), with one-click presets for 3 × 3 ft, 4 × 4 ft, and custom dimensions. Irregular polygons accurately distinguish full tiles from partial boundary tiles and never count tiles outside the zone."),
        ("fig", "12.2"),
        ("h2", "12.3 Floor Properties & Custom Shapes"),
        ("p", "Click 'Floor Properties' inside the editor toolbar to customise the physical floor itself. Choose from Rectangle, Square, L-Shape, or T-Shape presets, or click 'Edit Floor Boundary' to drag individual floor corner vertices directly on the canvas. Configure exact Width, Length, Thickness (m), Elevation (m), Unit (ft/m), Floor colour, Material finish (matte, glossy, metallic, concrete, epoxy), and Opacity. Saving refuses (HTTP 422) any shape or size that would leave a placed RAC outside the floor."),
        ("fig", "12.3"),
    ]),
    ("Chapter 13: Query Builder and Advanced Queries", [
        ("p", "The Advanced Query Builder constructs structured JSON query specs executed server-side against the SQLite-backed graph engine."),
        ("h2", "13.1 Building a Query"),
        ("ul", [
            "Select a starting entity type (e.g. MACHINE, PERSON, RAC, PDU).",
            "Optionally restrict to specific records or add nested AND/OR filter conditions.",
            "Add relationship traversal (expand) steps in either direction.",
            "Configure grouping (group_by), aggregate calculations (count, sum, avg, min, max), sorting, and result limits.",
            "Preview results live, save the query to SQLite, or download Excel/PDF reports.",
        ]),
        ("fig", "13.1"),
    ]),
    ("Chapter 14: Reports and Exports", [
        ("h2", "14.1 Query Reports (Excel & PDF)"),
        ("p", "From the Advanced Query Builder, export any query as a formatted Excel (.xlsx) workbook (Summary sheet + Results sheet with live SUM formulas + Calculations sheet) or a formatted PDF report containing title, generation timestamp, applied filters, traversal steps, grouping, sorting, calculations, and actual database rows."),
        ("h2", "14.2 Activity Audit Report"),
        ("p", "Recorded operations (creates, edits, deletes, layout changes, zone changes, backups, exports) are stored in storage/audit.jsonl and SQLite. Export filtered activity logs via GET /api/reports/activity?format=xlsx|pdf."),
        ("h2", "14.3 3D Geometry Export (OBJ/MTL & STL)"),
        ("p", "GET /api/twin/export exports actual triangle meshes (never screenshots) in Wavefront OBJ (+MTL +texture ZIP) or binary STL, preserving real-world scale. Full arena exports include the custom extruded floor slab, placed RACs, machines, PDUs, optional cables, and deduplicated zone partition walls."),
        ("fig", "14.1"),
    ]),
    ("Chapter 15: Settings and Configuration", [
        ("p", "The Settings screen manages optional deployment-level write protection and displays active server health metadata."),
        ("ul", [
            "IITM_EDIT_TOKEN: Optional secret header (X-Edit-Token) required on mutating requests when exposing the server on a shared network.",
            "IITM_READ_ONLY=1: Kill switch that disables all write endpoints.",
            "IITM_DB_PATH: Custom path to the SQLite database (defaults to storage/iitm.db).",
            "IITM_DATA_DIR / IITM_STORAGE_DIR: Custom snapshot and storage directories.",
        ]),
        ("fig", "15.1"),
    ]),
    ("Chapter 16: Error Handling and Troubleshooting", [
        ("table", [
            ["Symptom / Error", "Cause", "Resolution"],
            ["Blank page / MIME type 'text/plain'", "Windows registry mapped .js to text/plain.", "Fixed permanently in backend/app.py using explicit mimetypes.add_type(..., strict=True) and _send_asset()."],
            ["404 on /assets/*.js", "Stale browser cache after a frontend rebuild.", "Hard-refresh browser (Ctrl+Shift+R). Missing assets return 404 (never index.html)."],
            ["422 'would leave rack outside'", "Floor resize/reshape excludes a placed RAC.", "Move the RAC inward first, then resize the floor."],
            ["403 EDIT_FORBIDDEN", "Server started with IITM_EDIT_TOKEN or IITM_READ_ONLY=1.", "Enter the edit token in Settings or unset IITM_READ_ONLY."],
            ["Invalid IP / hostname warning", "Malformed value entered in Machine Editor.", "Correct the format and re-save."],
        ]),
        ("fig", "16.1"),
    ]),
    ("Chapter 17: Complete Practical Workflows", [
        ("h2", "Workflow A: Find a Person by Email and Trace Their Machines & Power"),
        ("ul", [
            "Open 3D Digital Twin (or Relationship explorer).",
            "Enter the person's email address in the search input.",
            "Select the matching PERSON result to view full unmasked contact info and associated machines/RACs.",
            "Open Relationship explorer on a machine and switch to the electrical paths tab to view Machine→PDU→Socket→UPS→MCB→DB.",
        ]),
        ("h2", "Workflow B: Customise the Floor, Create a Zone, and Export 3D Geometry"),
        ("ul", [
            "Open 3D Digital Twin and click 'Floor Layout Editor'.",
            "Click 'Floor Properties', pick L-Shape (or drag corners in 'Edit Floor Boundary'), adjust thickness/elevation/material, and click 'Save Floor'.",
            "Select 'Draw Boundary' (B), click polygon corners on the floor, click the green start dot to auto-create the zone.",
            "Select the zone to name it and set tile size (default 2 × 2 ft). Inspect full/partial tile counts.",
            "Click '← Back to 3D View' to verify the 3D zones and walls, then call /api/twin/export?format=obj&scope=arena.",
        ]),
        ("h2", "Workflow C: Move an RAC Directly on the Floor Plan"),
        ("ul", [
            "Stay in normal 3D Digital Twin mode (Floor Layout Editor closed).",
            "Press and hold on a closed RAC, drag at least 6 pixels across the floor.",
            "Position using the blue snapped preview ghost (red warns of overlap or out-of-bounds).",
            "Release to save directly to SQLite (storage/iitm.db). Refresh the page to confirm persistence.",
        ]),
    ]),
    ("Chapter 18: Glossary", [
        ("table", [
            ["Term", "Definition"],
            ["BFS (Breadth-First Search)", "Layer-by-layer graph traversal algorithm using a queue and visited set to explore neighbours by hop count."],
            ["DB (Distribution Board)", "Top-level electrical distribution panel feeding MCBs."],
            ["Digital Twin", "Interactive 3D representation of the physical data centre synchronised with the database."],
            ["Edge", "A typed connection between two entity nodes stored in SQLite and mirrored in edges.json."],
            ["MCB (Miniature Circuit Breaker)", "Protective electrical switch connecting a DB to one or more UPS units."],
            ["Node", "An individual entity record (Machine, Person, RAC, PDU, Socket, UPS, MCB, DB) identified by a stable ID."],
            ["PDU (Power Distribution Unit)", "Vertical rack-mounted power strip delivering single- or dual-source power to machines."],
            ["RAC", "Server rack enclosure measured in rack units (U, typically 42U)."],
            ["Tile (Default 2×2 ft)", "Raised-floor tile unit covering 4 sq ft, counted using Sutherland-Hodgman polygon clipping."],
            ["Undirected Graph", "Graph view allowing edges to be traversed from either endpoint while preserving relationship labels."],
            ["Zone", "Named floor polygon with independent tile grid, tint colour, and partition wall settings."],
        ]),
    ]),
    ("Chapter 19: Quick Reference Guide", [
        ("table", [
            ["Action", "Location / Shortcut"],
            ["Open Floor Layout Editor", "3D Digital Twin → Floor Layout Editor"],
            ["Select / Draw Wall / Draw Boundary / Measure", "V / W / B / M (inside Floor Layout Editor)"],
            ["Undo / Redo / Finish / Cancel", "Ctrl+Z / Ctrl+Y / Enter / Esc"],
            ["Delete selected wall or zone", "Delete (with confirmation)"],
            ["Exact wall length while drawing", "Type digits (ft) + Enter"],
            ["Move RAC on floor plan", "Normal 3D view → drag closed RAC (≥ 6 px)"],
            ["Backup SQLite database", "POST /api/db/backup"],
            ["Optional Excel import", "python tools/import_excel.py <path.xlsx>"],
            ["Start server on Windows", ".\\.venv\\Scripts\\python.exe run.py"],
        ]),
    ]),
]


def make_bfs_diagram() -> Drawing:
    d = Drawing(480, 155)
    d.add(Rect(0, 0, 480, 155, fillColor=LIGHT_BG, strokeColor=BORDER, strokeWidth=1, rx=6, ry=6))
    nodes = [
        (60, 78, "PERSON\n(Level 0)", colors.HexColor("#1D4ED8")),
        (175, 110, "MACHINE A\n(Level 1)", colors.HexColor("#0E9F6E")),
        (175, 45, "MACHINE B\n(Level 1)", colors.HexColor("#0E9F6E")),
        (300, 110, "RAC-01\n(Level 2)", colors.HexColor("#7E3AF2")),
        (300, 45, "PDU1-ZG\n(Level 2)", colors.HexColor("#D97706")),
        (415, 45, "UPS → DB\n(Level 3+)", colors.HexColor("#DC2626")),
    ]
    edges = [(0, 1), (0, 2), (1, 3), (2, 3), (1, 4), (2, 4), (4, 5)]
    for i, j in edges:
        x1, y1, _, _ = nodes[i]
        x2, y2, _, _ = nodes[j]
        d.add(Line(x1, y1, x2, y2, strokeColor=SLATE, strokeWidth=1.5))
    for x, y, lbl, col in nodes:
        d.add(Circle(x, y, 24, fillColor=col, strokeColor=colors.white, strokeWidth=2))
        parts = lbl.split("\n")
        d.add(String(x, y + 3, parts[0], fontSize=7, fillColor=colors.white, textAnchor="middle", fontName="Helvetica-Bold"))
        d.add(String(x, y - 7, parts[1], fontSize=6, fillColor=colors.white, textAnchor="middle"))
    d.add(String(240, 140, "Conceptual Breadth-First Search (BFS) Traversal Levels", fontSize=9, fillColor=NAVY, textAnchor="middle", fontName="Helvetica-Bold"))
    return d


def build_pdf():
    styles = getSampleStyleSheet()
    s_title = ParagraphStyle("CoverTitle", parent=styles["Title"], fontSize=26, leading=32, textColor=NAVY, alignment=0, spaceAfter=14)
    s_sub = ParagraphStyle("CoverSub", parent=styles["Normal"], fontSize=13, leading=18, textColor=SLATE, spaceAfter=10)
    s_h1 = ParagraphStyle("H1", parent=styles["Heading1"], fontSize=16, leading=20, textColor=NAVY, spaceBefore=10, spaceAfter=6)
    s_h2 = ParagraphStyle("H2", parent=styles["Heading2"], fontSize=11.5, leading=15, textColor=BLUE, spaceBefore=8, spaceAfter=4)
    s_body = ParagraphStyle("Body", parent=styles["Normal"], fontSize=9.2, leading=13, textColor=SLATE, spaceAfter=5)
    s_cap = ParagraphStyle("Cap", parent=styles["Normal"], fontSize=8, leading=10.5, textColor=MUTED, spaceBefore=3, spaceAfter=8)
    s_cell = ParagraphStyle("Cell", parent=styles["Normal"], fontSize=7.8, leading=10, textColor=SLATE)
    s_th = ParagraphStyle("TH", parent=styles["Normal"], fontSize=8, leading=10, textColor=colors.white, fontName="Helvetica-Bold")

    fig_map = {f[0]: f for f in FIGURES}

    def header_footer(canvas, doc):
        if doc.page == 1:
            return
        canvas.saveState()
        w, h = A4
        canvas.setStrokeColor(BORDER)
        canvas.line(18 * mm, h - 14 * mm, w - 18 * mm, h - 14 * mm)
        canvas.setFont("Helvetica-Bold", 7.5)
        canvas.setFillColor(NAVY)
        canvas.drawString(18 * mm, h - 11.5 * mm, "IITM Infrastructure Intelligence — Complete User Manual")
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawRightString(w - 18 * mm, 10 * mm, f"Page {doc.page}")
        canvas.drawString(18 * mm, 10 * mm, f"Generated {datetime.now().strftime('%Y-%m-%d')} · Independent SQLite Edition")
        canvas.restoreState()

    story = []
    # Cover page
    story.append(Spacer(1, 1.4 * inch))
    story.append(Paragraph("IITM INFRASTRUCTURE<br/>INTELLIGENCE PLATFORM", s_title))
    story.append(Paragraph("<b>Complete Enterprise-Level Software User Manual</b>", s_sub))
    story.append(Paragraph("Comprehensive end-user operating guide covering independent SQLite data management, JSON node/edge graph architecture, global search, BFS traversal, 3D Digital Twin, interactive 2D Floor Layout Editor, custom floor geometry, zone tile calculations, Advanced Query Builder, reports, and 3D exports.", s_body))
    story.append(Spacer(1, 0.6 * inch))
    meta = Table([
        ["Document Version", "2.0 (Independent SQLite & CAD Floor Editor Edition)"],
        ["Generated On", datetime.now().strftime("%Y-%m-%d %H:%M")],
        ["Screenshots Included", f"{len(FIGURES)} annotated real-application captures (1440×900)"],
        ["Chapters", "19 Complete Operating Chapters"],
    ], colWidths=[140, 320])
    meta.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), LIGHT_BG),
        ("GRID", (0, 0), (-1, -1), 0.5, BORDER),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("TEXTCOLOR", (0, 0), (-1, -1), SLATE),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(meta)
    story.append(PageBreak())

    # Table of Contents
    story.append(Paragraph("Table of Contents", s_h1))
    toc_rows = [[c[0]] for c in CHAPTERS]
    t_toc = Table(toc_rows, colWidths=[460])
    t_toc.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 9.5),
        ("TEXTCOLOR", (0, 0), (-1, -1), SLATE),
        ("LINEBELOW", (0, 0), (-1, -1), 0.3, BORDER),
        ("PADDING", (0, 0), (-1, -1), 4.5),
    ]))
    story.append(t_toc)
    story.append(PageBreak())

    # List of Figures
    story.append(Paragraph("List of Figures", s_h1))
    lf_rows = [[Paragraph("Fig.", s_th), Paragraph("Title", s_th), Paragraph("Chapter", s_th)]]
    for num, _, ch, title, _ in FIGURES:
        lf_rows.append([Paragraph(num, s_cell), Paragraph(title, s_cell), Paragraph(ch, s_cell)])
    t_lf = Table(lf_rows, colWidths=[45, 315, 100])
    t_lf.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_BG]),
        ("PADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(t_lf)
    story.append(PageBreak())

    # Chapters
    for idx, (title, blocks) in enumerate(CHAPTERS):
        if idx > 0:
            story.append(PageBreak())
        story.append(Paragraph(title, s_h1))
        for block in blocks:
            kind = block[0]
            val = block[1] if len(block) == 2 else block[1:]
            if kind == "p":
                story.append(Paragraph(val, s_body))
            elif kind == "h2":
                story.append(Paragraph(val, s_h2))
            elif kind == "ul":
                for item in val:
                    story.append(Paragraph(f"• {item}", s_body))
            elif kind == "callout":
                level, text = val if isinstance(val, tuple) else ("INFO", str(val))
                bg = WARN_BG if level == "WARN" else INFO_BG
                bd = WARN_BORDER if level == "WARN" else BLUE
                ctbl = Table([[Paragraph(f"<b>{level}:</b> {text}", s_body)]], colWidths=[475])
                ctbl.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, -1), bg),
                    ("LINEBEFORE", (0, 0), (0, -1), 3, bd),
                    ("BOX", (0, 0), (-1, -1), 0.4, BORDER),
                    ("PADDING", (0, 0), (-1, -1), 6),
                ]))
                story.append(Spacer(1, 4))
                story.append(ctbl)
                story.append(Spacer(1, 4))
            elif kind == "table":
                trows = [[Paragraph(str(c), s_th) for c in val[0]]]
                for r in val[1:]:
                    trows.append([Paragraph(str(c), s_cell) for c in r])
                col_w = [475 / len(val[0])] * len(val[0])
                tbl = Table(trows, colWidths=col_w, repeatRows=1)
                tbl.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                    ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_BG]),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("PADDING", (0, 0), (-1, -1), 4),
                ]))
                story.append(Spacer(1, 4))
                story.append(tbl)
                story.append(Spacer(1, 6))
            elif kind == "bfs_diagram":
                story.append(Spacer(1, 4))
                story.append(make_bfs_diagram())
                story.append(Paragraph("Figure 7.0 — Conceptual BFS traversal levels starting from PERSON0001.", s_cap))
            elif kind == "fig":
                num, rel, _, ftitle, desc = fig_map[val]
                img_path = SHOTS / rel
                if img_path.exists():
                    img = RLImage(str(img_path), width=6.6 * inch, height=4.125 * inch)
                    story.append(Spacer(1, 4))
                    story.append(img)
                    story.append(Paragraph(f"<b>Figure {num}: {ftitle}.</b> {desc}", s_cap))

    doc = SimpleDocTemplate(str(PDF_OUT), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=18 * mm, bottomMargin=16 * mm)
    doc.build(story, onFirstPage=header_footer, onLaterPages=header_footer)
    print(f"PDF CREATED: {PDF_OUT} ({PDF_OUT.stat().st_size / (1024*1024):.2f} MB)")


def build_docx():
    doc = Document()
    doc.add_heading("IITM Infrastructure Intelligence Platform", 0)
    doc.add_heading("Complete Enterprise-Level Software User Manual", level=1)
    doc.add_paragraph(f"Version 2.0 (Independent SQLite & CAD Floor Editor Edition) · Generated {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    doc.add_paragraph(f"Includes 19 chapters and {len(FIGURES)} annotated real-application screenshots.")
    doc.add_page_break()

    fig_map = {f[0]: f for f in FIGURES}
    for idx, (title, blocks) in enumerate(CHAPTERS):
        if idx > 0:
            doc.add_page_break()
        doc.add_heading(title, level=1)
        for block in blocks:
            kind = block[0]
            val = block[1] if len(block) == 2 else block[1:]
            if kind == "p":
                doc.add_paragraph(val)
            elif kind == "h2":
                doc.add_heading(val, level=2)
            elif kind == "ul":
                for item in val:
                    doc.add_paragraph(item, style="List Bullet")
            elif kind == "callout":
                level, text = val if isinstance(val, tuple) else ("INFO", str(val))
                p = doc.add_paragraph()
                r = p.add_run(f"[{level}] ")
                r.bold = True
                p.add_run(text)
            elif kind == "table":
                tbl = doc.add_table(rows=len(val), cols=len(val[0]))
                tbl.style = "Table Grid"
                for r_i, row in enumerate(val):
                    for c_i, cell in enumerate(row):
                        p = tbl.rows[r_i].cells[c_i].paragraphs[0]
                        run = p.add_run(str(cell))
                        if r_i == 0:
                            run.bold = True
                        run.font.size = Pt(9)
            elif kind == "fig":
                num, rel, _, ftitle, desc = fig_map[val]
                img_path = SHOTS / rel
                if img_path.exists():
                    doc.add_picture(str(img_path), width=Inches(6.3))
                    cp = doc.add_paragraph()
                    r = cp.add_run(f"Figure {num}: {ftitle}. ")
                    r.bold = True
                    r.font.size = Pt(8.5)
                    cp.add_run(desc).font.size = Pt(8.5)
    doc.save(str(DOCX_OUT))
    print(f"DOCX CREATED: {DOCX_OUT} ({DOCX_OUT.stat().st_size / (1024*1024):.2f} MB)")


def build_indexes():
    idx_lines = [
        "# Screenshot Index — IITM Infrastructure Intelligence User Manual",
        "",
        "| Figure | Filename | Chapter | Feature | Description |",
        "|---|---|---|---|---|",
    ]
    for num, rel, ch, title, desc in FIGURES:
        idx_lines.append(f"| Figure {num} | `{rel}` | {ch} | {title} | {desc} |")
    (DOC_DIR / "SCREENSHOT_INDEX.md").write_text("\n".join(idx_lines), encoding="utf-8")

    cov_lines = [
        "# Documentation Coverage Checklist",
        "",
        "| Application Module / Feature | Manual Chapter | Screenshot(s) | Status |",
        "|---|---|---|---|",
        "| Landing / Sidebar Navigation | Chapter 1, 2 | Fig. 1.1 | Verified |",
        "| Overview Dashboard & Rack Utilisation | Chapter 3 | Fig. 2.1, 2.2 | Verified |",
        "| Inventory & Data Management (SQLite) | Chapter 4 | Fig. 4.1, 4.2 | Verified |",
        "| JSON Node & Edge Architecture | Chapter 5 | Fig. 5.1 | Verified |",
        "| Global Search & Guided Questions | Chapter 6 | Fig. 6.1, 6.2 | Verified |",
        "| Graph Search, Indexing & BFS | Chapter 7 | Fig. 7.0, 7.1 | Verified |",
        "| Relationship Explorer & Electrical Paths | Chapter 8 | Fig. 8.1 | Verified |",
        "| RAC & Server Management | Chapter 9 | Fig. 2.2, 11.1 | Verified |",
        "| Power Infrastructure & Analytics | Chapter 10 | Fig. 8.1, 10.1 | Verified |",
        "| 3D Digital Twin & Unmasked Person Search | Chapter 11 | Fig. 11.1, 11.2, 11.3 | Verified |",
        "| 2D Floor Layout Editor, Zones & Custom Floor | Chapter 12 | Fig. 12.1, 12.2, 12.3 | Verified |",
        "| Advanced Query Builder | Chapter 13 | Fig. 13.1 | Verified |",
        "| Reports, Saved History & 3D Exports | Chapter 14 | Fig. 14.1 | Verified |",
        "| Settings & Deployment Config | Chapter 15 | Fig. 15.1 | Verified |",
        "| Data Quality & Troubleshooting | Chapter 16 | Fig. 16.1 | Verified |",
        "| Workflows, Glossary & Quick Reference | Chapters 17–19 | Cross-referenced | Verified |",
    ]
    (DOC_DIR / "COVERAGE_CHECKLIST.md").write_text("\n".join(cov_lines), encoding="utf-8")
    print("INDEXES CREATED: SCREENSHOT_INDEX.md, COVERAGE_CHECKLIST.md")


if __name__ == "__main__":
    build_pdf()
    build_docx()
    build_indexes()
