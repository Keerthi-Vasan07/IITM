"""Annotate captured screenshots with crisp red outlines, numbered markers, arrows, and labels."""
from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

BASE = Path("documentation/screenshots")
RED = (220, 38, 38)
WHITE = (255, 255, 255)
DARK = (15, 23, 42)


def get_font(size: int):
    for name in ("arialbd.ttf", "DejaVuSans-Bold.ttf", "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/segoeui.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


# folder, filename, list of (number, (x1, y1, x2, y2), label)
SPECS = [
    ("01-introduction", "landing-overview.png", [
        (1, (8, 8, 225, 892), "Main Navigation Sidebar"),
        (2, (240, 88, 1415, 240), "Entity Count Cards"),
        (3, (240, 290, 1415, 445), "Capacity & Power KPIs"),
    ]),
    ("02-dashboard", "dashboard-overview.png", [
        (1, (240, 16, 1080, 74), "Page Title & Data Version"),
        (2, (240, 88, 1415, 240), "Clickable Entity Summary Cards"),
        (3, (240, 495, 1415, 590), "Data Quality Summary"),
    ]),
    ("02-dashboard", "dashboard-racks.png", [
        (1, (240, 200, 1415, 580), "Per-Rack U Utilisation Bars"),
        (2, (240, 610, 1415, 690), "Rating Disclaimer Notice"),
    ]),
    ("03-data-management", "inventory-view.png", [
        (1, (240, 16, 1415, 120), "Inventory Tabs & Actions"),
        (2, (240, 140, 1415, 820), "Live SQLite-Backed Records"),
    ]),
    ("03-data-management", "data-management.png", [
        (1, (240, 16, 1415, 110), "Data Management Controls"),
        (2, (240, 125, 1415, 600), "Backup, Export & Sync Status"),
    ]),
    ("04-json-architecture", "explorer-entity-detail.png", [
        (1, (240, 120, 620, 500), "Search & Matching Nodes"),
        (2, (640, 120, 1415, 820), "Entity Attributes & Relationships"),
    ]),
    ("05-global-search", "guided-questions.png", [
        (1, (240, 16, 1415, 100), "Guided Question Interface"),
        (2, (240, 120, 1415, 760), "Structured Entity Operations"),
    ]),
    ("05-global-search", "explorer-search.png", [
        (1, (255, 130, 600, 175), "Global Record Search Input"),
        (2, (255, 185, 600, 420), "Ranked Match Results"),
    ]),
    ("06-graph-search", "explorer-tree.png", [
        (1, (640, 120, 1415, 220), "Traversal Controls & Tabs"),
        (2, (640, 235, 1415, 760), "BFS Neighbour Relationship Tree"),
    ]),
    ("07-relationships", "explorer-power-paths.png", [
        (1, (640, 120, 1415, 225), "Path Direction Selector"),
        (2, (640, 240, 1415, 700), "Complete Electrical Chains"),
    ]),
    ("09-power-management", "analytics-view.png", [
        (1, (240, 16, 1415, 100), "Analytics Header"),
        (2, (240, 115, 1415, 820), "Power & Capacity Breakdowns"),
    ]),
    ("10-digital-twin", "twin-overview.png", [
        (1, (240, 12, 680, 62), "Global Infrastructure Search"),
        (2, (690, 12, 1425, 62), "Twin & Floor Editor Toolbar"),
        (3, (260, 100, 1400, 820), "3D Arena (Zone-Only Grids)"),
    ]),
    ("10-digital-twin", "twin-search-person.png", [
        (1, (240, 12, 680, 62), "Search by Name / Email / Mobile"),
        (2, (240, 66, 760, 320), "Full Contact & Connected Machines"),
    ]),
    ("10-digital-twin", "twin-with-zones.png", [
        (1, (260, 110, 1410, 825), "3D Zones, Walls & Clipped Grids"),
        (2, (1170, 850, 1432, 892), "Power Branch Legend"),
    ]),
    ("11-floor-editor", "floor-editor-overview.png", [
        (1, (8, 4, 1150, 50), "CAD Toolbar (Tools, Snap, Zoom)"),
        (2, (1160, 4, 1432, 50), "Exit to 3D Digital Twin"),
        (3, (12, 65, 1135, 855), "Top-Down Orthographic Floor Canvas"),
        (4, (1152, 60, 1432, 855), "Zones & Properties Panel"),
    ]),
    ("11-floor-editor", "floor-editor-zone-selected.png", [
        (1, (60, 120, 1080, 800), "Selected Zone + Clipped Tile Grid"),
        (2, (1152, 60, 1432, 700), "Zone Dimensions & Tile Counts"),
        (3, (12, 862, 1425, 896), "Live Cursor & Snap Status Bar"),
    ]),
    ("11-floor-editor", "floor-editor-floor-properties.png", [
        (1, (1152, 60, 1432, 780), "Floor Shape, Dimensions & Material"),
        (2, (12, 65, 1135, 855), "Floor Boundary & Placed RACs"),
    ]),
    ("12-query-builder", "query-builder.png", [
        (1, (240, 16, 1415, 105), "Query Builder Header & Presets"),
        (2, (240, 120, 1415, 800), "Entity, Filter, Join & Report Controls"),
    ]),
    ("13-reports", "saved-history.png", [
        (1, (240, 16, 1415, 110), "Saved Queries & History"),
        (2, (240, 125, 1415, 720), "Recent Executed Query Records"),
    ]),
    ("14-settings", "settings-page.png", [
        (1, (240, 16, 1415, 110), "Platform Settings"),
        (2, (240, 125, 1415, 620), "Editing Token & Configuration"),
    ]),
    ("15-troubleshooting", "data-quality.png", [
        (1, (240, 16, 1415, 105), "Data Quality Overview"),
        (2, (240, 120, 1415, 820), "Detected Findings & Diagnostics"),
    ]),
]


def annotate_one(folder: str, fname: str, boxes: list):
    src = BASE / folder / "raw" / fname
    if not src.exists():
        print(f"SKIP missing: {src}")
        return
    dst_dir = BASE / folder / "annotated"
    dst_dir.mkdir(parents=True, exist_ok=True)
    img = Image.open(src).convert("RGBA")
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font = get_font(16)
    lfont = get_font(13)

    for num, (x1, y1, x2, y2), label in boxes:
        draw.rectangle([x1, y1, x2, y2], outline=RED + (235,), width=3)
        # Number badge
        bx, by = max(14, x1 + 4), max(14, y1 + 4)
        draw.ellipse([bx - 12, by - 12, bx + 12, by + 12], fill=RED + (245,), outline=WHITE + (255,), width=2)
        draw.text((bx - 4, by - 9), str(num), fill=WHITE + (255,), font=font)
        # Label pill
        tw = draw.textlength(label, font=lfont)
        lx, ly = min(img.width - tw - 16, bx + 16), max(4, by - 10)
        draw.rounded_rectangle([lx, ly, lx + tw + 12, ly + 22], radius=4, fill=DARK + (225,))
        draw.text((lx + 6, ly + 3), label, fill=WHITE + (255,), font=lfont)

    out = Image.alpha_composite(img, overlay).convert("RGB")
    out.save(dst_dir / fname, "PNG", optimize=True)
    print(f"ANNOTATED: {folder}/annotated/{fname}")


def main():
    for folder, fname, boxes in SPECS:
        annotate_one(folder, fname, boxes)
    print("ANNOTATION COMPLETE.")


if __name__ == "__main__":
    main()
