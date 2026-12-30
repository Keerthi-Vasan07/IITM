"""Generate the 12 clean architectural and workflow diagrams in query-doc/diagrams/."""
from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

OUT = Path("query-doc/diagrams")
OUT.mkdir(parents=True, exist_ok=True)

BG = (255, 255, 255)
NAVY = (15, 41, 74)
BLUE = (37, 99, 235)
LIGHT = (239, 246, 255)
SLATE = (51, 65, 85)
BORDER = (148, 163, 184)
GREEN = (14, 159, 110)
AMBER = (217, 119, 6)


def font(sz: int, bold=False):
    for p in (("C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf"),):
        try:
            return ImageFont.truetype(p, sz)
        except OSError:
            pass
    return ImageFont.load_default()


def box(d, x, y, w, h, title, sub="", fill=LIGHT, border=BLUE, tc=NAVY):
    d.rounded_rectangle([x, y, x + w, y + h], radius=10, fill=fill, outline=border, width=2)
    f1, f2 = font(15, True), font(12, False)
    tw = d.textlength(title, font=f1)
    d.text((x + (w - tw) / 2, y + (14 if sub else h / 2 - 9)), title, fill=tc, font=f1)
    if sub:
        sw = d.textlength(sub, font=f2)
        d.text((x + (w - sw) / 2, y + 36), sub, fill=SLATE, font=f2)


def arrow(d, x1, y1, x2, y2, col=SLATE):
    d.line([x1, y1, x2, y2], fill=col, width=2)
    if abs(x2 - x1) >= abs(y2 - y1):
        s = 1 if x2 > x1 else -1
        d.polygon([(x2, y2), (x2 - 8 * s, y2 - 5), (x2 - 8 * s, y2 + 5)], fill=col)
    else:
        s = 1 if y2 > y1 else -1
        d.polygon([(x2, y2), (x2 - 5, y2 - 8 * s), (x2 + 5, y2 - 8 * s)], fill=col)


def flow_diagram(fname: str, title: str, steps: list[tuple[str, str]]):
    W, H = 960, 260
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W - 1, H - 1], outline=(226, 232, 240), width=2)
    d.text((24, 18), title, fill=NAVY, font=font(18, True))
    n = len(steps)
    bw = int((W - 60 - (n - 1) * 28) / n)
    y = 95
    for i, (t, s) in enumerate(steps):
        x = 30 + i * (bw + 28)
        box(d, x, y, bw, 82, t, s)
        if i < n - 1:
            arrow(d, x + bw + 2, y + 41, x + bw + 26, y + 41)
    img.save(OUT / fname, "PNG")


def main():
    flow_diagram("01-qb-overall-workflow.png", "1. Advanced Query Builder Overall Workflow",
                 [("1. Start Entity", "from.entity / ids"), ("2. Filter (where)", "AND / OR / NOT"),
                  ("3. Expand", "Follow relationships"), ("4. Calculate & Group", "Measures + group_by"),
                  ("5. Sort & Export", "Table, Chart, XLSX/PDF")])
    flow_diagram("02-query-lifecycle.png", "2. Query Construction & Validation Lifecycle",
                 [("UI Spec Edit", "React state"), ("Live Validate", "POST /api/query/validate"),
                  ("Execute", "POST /api/query/execute"), ("Cache Check", "DataStore LRU"),
                  ("Render / Export", "Results & Reports")])
    flow_diagram("03-entity-attribute-selection.png", "3. Entity & Dynamic Attribute Selection",
                 [("Schema Discovery", "build_schema(ds)"), ("Built-in Fields", "FIELD_META labels/units"),
                  ("Dynamic Fields", "attributes.json"), ("Computed Fields", "used_u, pct, etc."),
                  ("Output Columns", "select[] projection")])
    flow_diagram("04-filter-evaluation.png", "4. Two-Valued Filter Evaluation",
                 [("Field Value", "ds.value(eid, field)"), ("Type Check", "string/number/bool/list"),
                  ("Operator", "eq..between..is_null"), ("Missing Handling", "NULL fails eq/gt/in"),
                  ("Pass / Reject", "Boolean predicate")])
    flow_diagram("05-and-or-logic.png", "5. AND / OR / NOT Condition Logic",
                 [("AND Group", "All children True"), ("OR Group", "Any child True"),
                  ("NOT Group", "1 child negated"), ("Exists Subtree", "min_count / max_count"),
                  ("Combined Root", "where / having")])
    flow_diagram("06-node-edge-graph.png", "6. Infrastructure Node-Edge Graph Representation",
                 [("PERSON", "ASSOCIATED_WITH"), ("MACHINE", "INSTALLED_IN"),
                  ("RAC", "Rack enclosure"), ("PDU → SOCKET", "CONNECTED_TO_*"),
                  ("UPS → MCB → DB", "Electrical supply")])
    flow_diagram("07-relationship-traversal.png", "7. Multi-Hop Relationship Traversal (expand)",
                 [("Subject Alias", "Starting records"), ("Step 1 (expand)", "Forward or Reverse"),
                  ("Step Filter", "Optional per-hop"), ("Distinct Frontier", "Deduplicates paths"),
                  ("Next Alias", "Feeds measures/select")])
    flow_diagram("08-bfs-execution-flow.png", "8. Undirected BFS Execution Flow",
                 [("AttributeIndex", "O(1) start lookup"), ("Queue + Visited", "FIFO + cycle guard"),
                  ("Depth 0..N", "Hop-by-hop expand"), ("Undirected Adj", "out_adj + in_adj"),
                  ("Paths & Nodes", "Preserves labels")])
    flow_diagram("09-attribute-indexing.png", "9. Dynamic Attribute Indexing Workflow",
                 [("JSON / SQLite", "Source of truth"), ("Normalize", "lower email / mobile"),
                  ("Hash Maps", "by_attr & global_exact"), ("Token Index", "Partial lookup"),
                  ("Incremental CRUD", "index_node / remove")])
    flow_diagram("10-grouping-aggregation.png", "10. Grouping & Aggregation Workflow",
                 [("Scope Rows", "Subject + expand"), ("Bucket Keys", "group_by aliases"),
                  ("Distinct Measure", "Count each ID once"), ("Status Badge", "complete/partial/unrec"),
                  ("Having Filter", "Keep matching groups")])
    flow_diagram("11-execution-result-gen.png", "11. Query Execution & Result Generation",
                 [("Validate Spec", "SpecError on invalid"), ("Resolve Refs", "unique / ambiguous"),
                  ("Execute Engine", "backend/engine.py"), ("Paginate", "offset + size (50)"),
                  ("Supporting Audit", "Included vs excluded")])
    flow_diagram("12-export-workflow.png", "12. Report Export Workflow (Excel & PDF)",
                 [("POST /api/query/report", "spec + format"), ("Full Row Fetch", "Up to 20,000 rows"),
                  ("Describe Spec", "Human-readable meta"), ("Build Artifact", "openpyxl / reportlab"),
                  ("Browser Download", ".xlsx or .pdf")])
    print("ALL 12 DIAGRAMS GENERATED.")


if __name__ == "__main__":
    main()
