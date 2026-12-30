"""Annotate all 12 Advanced Query Builder screenshots with red outlines, numbered markers, and labels."""
from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ORIG = Path("query-doc/screenshots/original")
ANN = Path("query-doc/screenshots/annotated")
ANN.mkdir(parents=True, exist_ok=True)
RED = (220, 38, 38)
WHITE = (255, 255, 255)
DARK = (15, 23, 42)


def get_font(size: int):
    for name in ("arialbd.ttf", "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/segoeui.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


SPECS = [
    ("01-qb-overview.png", [
        (1, (240, 100, 840, 145), "Preset Example Selector"),
        (2, (240, 165, 1020, 365), "1. Start With (Entity & Record Finder)"),
        (3, (1035, 165, 1410, 360), "Run, Validate & Save Controls"),
        (4, (1035, 385, 1410, 625), "Live JSON Query Structure"),
    ]),
    ("02-entity-selector-find.png", [
        (1, (255, 245, 495, 290), "Starting Entity Dropdown"),
        (2, (255, 298, 995, 345), "Find Specific Record Input & Button"),
        (3, (255, 350, 995, 405), "Matched Record + Add Chip"),
    ]),
    ("03-filter-conditions.png", [
        (1, (240, 385, 1020, 600), "2. Select Starting Records Where"),
        (2, (255, 470, 995, 580), "Field, Operator & Value Controls"),
    ]),
    ("04-and-or-groups.png", [
        (1, (255, 440, 500, 485), "AND / OR / NOT Group Selector"),
        (2, (255, 490, 995, 650), "Nested Condition Group"),
        (3, (255, 660, 690, 705), "Add Condition / Group / Relationship"),
    ]),
    ("05-relationship-paths.png", [
        (1, (240, 140, 1020, 430), "3. Follow Relationships (Expand Steps)"),
        (2, (255, 350, 690, 415), "Automatic Shortest Path Finder"),
    ]),
    ("06-calculate-and-group.png", [
        (1, (240, 260, 1020, 540), "4. Calculate (Count, Sum, Avg, Min, Max)"),
        (2, (240, 560, 1020, 760), "5. Group Results By"),
    ]),
    ("07-columns-sort-limit.png", [
        (1, (240, 140, 1020, 410), "Columns, Compare & Distinct Options"),
        (2, (240, 430, 1020, 680), "Sort Direction, Limit & Rank"),
    ]),
    ("08-query-executed-top.png", [
        (1, (1035, 165, 1410, 360), "Run Query & Save Controls"),
        (2, (1035, 385, 1410, 730), "Generated Query JSON"),
    ]),
    ("09-results-and-export.png", [
        (1, (240, 15, 760, 65), "Download Report (Excel .xlsx / PDF .pdf)"),
        (2, (240, 80, 1410, 840), "Executed Query Result Table"),
    ]),
    ("10-results-chart-tab.png", [
        (1, (240, 80, 620, 130), "Results / Chart / Compare Tabs"),
        (2, (240, 145, 1410, 720), "Interactive Result Bar Chart"),
    ]),
    ("11-json-editor-and-save.png", [
        (1, (1035, 15, 1410, 200), "Save Query Name & Buttons"),
        (2, (1035, 220, 1410, 650), "Editable JSON Spec Mode"),
    ]),
    ("12-saved-and-history.png", [
        (1, (240, 20, 1410, 120), "Saved Queries & History Tabs"),
        (2, (240, 135, 1410, 700), "Saved & Executed Query Records"),
    ]),
]


def main():
    font = get_font(15)
    lfont = get_font(13)
    for fname, boxes in SPECS:
        src = ORIG / fname
        if not src.exists():
            continue
        img = Image.open(src).convert("RGBA")
        ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        for num, (x1, y1, x2, y2), label in boxes:
            d.rectangle([x1, y1, x2, y2], outline=RED + (235,), width=3)
            bx, by = max(14, x1 + 6), max(14, y1 + 6)
            d.ellipse([bx - 12, by - 12, bx + 12, by + 12], fill=RED + (245,), outline=WHITE + (255,), width=2)
            d.text((bx - 4, by - 9), str(num), fill=WHITE + (255,), font=font)
            tw = d.textlength(label, font=lfont)
            lx, ly = min(img.width - tw - 16, bx + 16), max(4, by - 10)
            d.rounded_rectangle([lx, ly, lx + tw + 12, ly + 22], radius=4, fill=DARK + (225,))
            d.text((lx + 6, ly + 3), label, fill=WHITE + (255,), font=lfont)
        Image.alpha_composite(img, ov).convert("RGB").save(ANN / fname, "PNG", optimize=True)
        print("ANNOTATED:", fname)


if __name__ == "__main__":
    main()
