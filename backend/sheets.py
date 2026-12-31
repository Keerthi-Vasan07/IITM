"""Browser spreadsheet <-> the real XLSX workbook.

``read_sheet`` serialises one worksheet (values, formulas, styles, merges, sizes) for the grid.
``save_changes`` applies the browser's edits to the *actual* workbook with openpyxl, inside the
WorkbookService transaction (lock, revision check, backup, validation, atomic install, JSON regeneration).

Fidelity rules
* A cell is written only when its value / formula / style really differs from what the workbook holds,
  so untouched cells keep their exact original type, theme colours and number formats.
* Row / column insertions and deletions are replayed as structural operations (openpyxl shifts the
  cell styles; merged ranges and row/column sizes are shifted here), then the content is diffed.
* Formulas are stored as formulas.  The browser engine's computed value is kept as a side value so the
  JSON generator (which reads values) sees results even though openpyxl cannot write cached values.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import re
import threading
from copy import copy

from openpyxl import load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.styles.colors import COLOR_INDEX, Color
from openpyxl.utils import get_column_letter

import generate_json_v2 as gen

from .workbook import EditError, WorkbookService

MAX_ROWS, MAX_COLS = 20000, 400
REQUIRED_HEADERS = ("MACHINE NUMBER", "Position")
_THEME = ["FFFFFF", "000000", "E7E6E6", "44546A", "4472C4", "ED7D31", "A5A5A5", "FFC000", "5B9BD5", "70AD47"]
_BORDERS = ("top", "right", "bottom", "left")
_NAMED_COLORS = {
    "black": "FF000000", "white": "FFFFFFFF", "red": "FFFF0000", "green": "FF008000",
    "blue": "FF0000FF", "yellow": "FFFFFF00", "orange": "FFFFA500", "purple": "FF800080",
    "gray": "FF808080", "grey": "FF808080", "silver": "FFC0C0C0", "transparent": "00000000",
}
_HEX_RE = re.compile(r"^[0-9A-Fa-f]+$")
_RGB_RE = re.compile(r"^rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})(?:\s*,\s*([0-9.]+%?))?\s*\)$", re.I)
_log = logging.getLogger(__name__)
_lock = threading.Lock()
_cache: dict = {}


class _NoChange(Exception):
    """Raised inside the transaction when the browser's view equals the workbook (nothing to write)."""


# ------------------------------------------------------------------ colours / styles
def _hex(color) -> str | None:
    if color is None:
        return None
    try:
        if color.type == "rgb" and isinstance(color.rgb, str) and len(color.rgb) in (6, 8):
            return "#" + color.rgb[-6:].upper()
        if color.type == "theme" and color.theme is not None and color.theme < len(_THEME):
            return "#" + _THEME[color.theme]
        if color.type == "indexed" and color.indexed is not None and color.indexed < len(COLOR_INDEX):
            return "#" + COLOR_INDEX[color.indexed][-6:]
    except Exception:                                   # noqa: BLE001 - exotic colour definitions
        return None
    return None


def style_wire(cell) -> dict:
    """Compact, comparable description of the formatting the editor understands."""
    d: dict = {}
    f = cell.font
    if f:
        if f.b:
            d["b"] = 1
        if f.i:
            d["i"] = 1
        if f.u:
            d["u"] = 1
        if f.strike:
            d["st"] = 1
        if f.sz and abs(f.sz - 11) > 0.01:
            d["fs"] = float(f.sz)
        if f.name and f.name != "Calibri":
            d["fn"] = f.name
        c = _hex(f.color)
        if c and c != "#000000":
            d["fc"] = c
    fill = cell.fill
    if fill and fill.fill_type == "solid":
        c = _hex(fill.fgColor)
        if c:
            d["bg"] = c
    if cell.number_format and cell.number_format != "General":
        d["nf"] = cell.number_format
    a = cell.alignment
    if a:
        if a.horizontal in ("left", "center", "right"):
            d["ha"] = a.horizontal
        if a.vertical in ("top", "center", "bottom"):
            d["va"] = {"center": "middle"}.get(a.vertical, a.vertical)
        if a.wrap_text:
            d["wr"] = 1
    b = cell.border
    if b:
        bd = {}
        for side in _BORDERS:
            s = getattr(b, side)
            if s is not None and s.style:
                bd[side[0]] = [s.style, _hex(s.color) or "#000000"]
        if bd:
            d["bd"] = bd
    return d


def _normalize_argb(h, field: str = "color") -> str | None:
    """Normalize any colour input into a valid 8-digit openpyxl ARGB hex string, or None."""
    if isinstance(h, dict) and "rgb" in h:
        h = h.get("rgb")
    if h is None:
        return None
    if not isinstance(h, str):
        _log.warning("Ignoring non-string %s value: %r", field, type(h).__name__)
        return None
    raw = h.strip()
    if not raw:
        return None

    low = raw.lower()
    if low in _NAMED_COLORS:
        return _NAMED_COLORS[low]

    m = _RGB_RE.match(raw)
    if m:
        r, g, b = (max(0, min(255, int(m.group(i)))) for i in (1, 2, 3))
        a_raw = m.group(4)
        if a_raw is None:
            a = 255
        elif a_raw.endswith("%"):
            a = max(0, min(255, round(float(a_raw[:-1]) * 2.55)))
        else:
            af = float(a_raw)
            a = max(0, min(255, round(af * 255) if af <= 1.0 else round(af)))
        return f"{a:02X}{r:02X}{g:02X}{b:02X}"

    hx = raw.lstrip("#")
    if _HEX_RE.match(hx):
        if len(hx) == 8:
            return hx.upper()
        if len(hx) == 6:
            return "FF" + hx.upper()
        if len(hx) == 3:
            return "FF" + "".join(c * 2 for c in hx).upper()
        if len(hx) == 4:
            # CSS #RGBA -> ARGB
            r, g, b, a = (c * 2 for c in hx.upper())
            return f"{a}{r}{g}{b}"

    _log.warning("Ignoring invalid %s value: %r", field, raw[:40])
    return None


def _color(h, default: str | None = None, field: str = "color") -> Color | None:
    argb = _normalize_argb(h, field=field)
    if argb is None and default is not None:
        argb = _normalize_argb(default, field=field)
    return Color(rgb=argb) if argb else None


def apply_style(cell, d: dict):
    if not isinstance(d, dict):
        return
    f = copy(cell.font)
    fc = _color(d.get("fc"), field="font.color") if d.get("fc") else None
    cell.font = Font(name=d.get("fn", f.name or "Calibri"), sz=d.get("fs", 11), b=bool(d.get("b")), i=bool(d.get("i")),
                     u="single" if d.get("u") else None, strike=bool(d.get("st")),
                     color=fc, family=f.family, scheme=None)
    bg = _color(d.get("bg"), field="fill.fgColor") if d.get("bg") else None
    cell.fill = PatternFill("solid", fgColor=bg) if bg else PatternFill(fill_type=None)
    cell.number_format = d.get("nf", "General")
    cell.alignment = Alignment(horizontal=d.get("ha"), vertical={"middle": "center"}.get(d.get("va"), d.get("va")),
                               wrap_text=bool(d.get("wr")) or None)
    cur = cell.border
    bd = d.get("bd") if isinstance(d.get("bd"), dict) else {}
    if "bd" in d or any(getattr(getattr(cur, sd, None), "style", None) for sd in _BORDERS):
        sides = {}
        for side in _BORDERS:
            spec = bd.get(side[0])
            if isinstance(spec, (list, tuple)) and len(spec) >= 1 and spec[0]:
                col = _color(spec[1] if len(spec) > 1 else None, default="FF000000", field=f"border.{side}")
                sides[side] = Side(style=spec[0], color=col)
            else:
                sides[side] = Side()
        cell.border = Border(**sides)


def _same_style(a: dict, b: dict) -> bool:
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


# ------------------------------------------------------------------ values
def _wire_value(v):
    """(value, type) in the JSON the browser understands.  Types: n number, s string, b bool, d date."""
    if v is None:
        return None, None
    if isinstance(v, bool):
        return v, "b"
    if isinstance(v, (int, float)):
        return v, "n"
    if isinstance(v, (dt.datetime, dt.date, dt.time)):
        return v.isoformat(), "d"
    return str(v), "s"


def _norm_cmp(v):
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return float(v)
    return str(v)


def _eq_value(a, b) -> bool:
    return _norm_cmp(a) == _norm_cmp(b)


# ------------------------------------------------------------------ workbook cache
def _workbooks(svc: WorkbookService):
    """(formula workbook, cached-value workbook) for the current revision."""
    rev = svc.revision()
    with _lock:
        hit = _cache.get(svc.workbook_path)
        if hit and hit[0] == rev:
            return hit[1], hit[2], rev
        try:
            wf = load_workbook(svc.workbook_path)
            wv = load_workbook(svc.workbook_path, data_only=True)
        except Exception as exc:                          # noqa: BLE001
            raise EditError("WORKBOOK_UNREADABLE", f"The workbook cannot be read ({type(exc).__name__}).", 422)
        _cache[svc.workbook_path] = (rev, wf, wv)
        return wf, wv, rev


def list_sheets(svc: WorkbookService, racs: dict | None = None) -> dict:
    wf, _, rev = _workbooks(svc)
    by_sheet = {}
    for rid, r in (racs or {}).items():
        if r.get("status") == "active":
            by_sheet[r.get("sheet")] = rid
    out = []
    for ws in wf.worksheets:
        meta = ws.title.startswith("_")
        out.append(dict(name=ws.title, rows=ws.max_row, cols=ws.max_column, hidden=ws.sheet_state != "visible",
                        meta=meta, rac_id=by_sheet.get(ws.title)))
    return dict(workbook=svc.workbook_path.name, revision=rev, sheets=out, open_in_excel=svc.open_in_excel())


def _col_widths(ws) -> dict:
    out = {}
    for _, dim in ws.column_dimensions.items():
        if dim.width and dim.min and dim.max:
            for ci in range(dim.min, dim.max + 1):
                out[ci] = dim.width
    return out


def _px_width(chars):
    return int(round((chars if chars else 8.43) * 7 + 5))


def read_sheet(svc: WorkbookService, name: str) -> dict:
    wf, wv, rev = _workbooks(svc)
    if name not in wf.sheetnames:
        raise EditError("NOT_FOUND", f"No worksheet '{name}'.", 404)
    ws, wsv = wf[name], wv[name]
    side = svc.formula_values().get(name, {})
    rows = min(ws.max_row, MAX_ROWS)
    cols = min(ws.max_column, MAX_COLS)
    styles, style_idx, cells = [], {}, []
    for row in ws.iter_rows(min_row=1, max_row=rows, max_col=cols):
        for c in row:
            if c.__class__.__name__ == "MergedCell":
                continue
            raw = c.value
            sd = style_wire(c)
            if raw is None and not sd:
                continue
            f = None
            if isinstance(raw, str) and raw.startswith("="):
                f = raw
                raw = wsv[c.coordinate].value
                if raw is None:
                    raw = side.get(c.coordinate)
            v, t = _wire_value(raw)
            si = -1
            if sd:
                key = json.dumps(sd, sort_keys=True)
                if key not in style_idx:
                    style_idx[key] = len(styles)
                    styles.append(sd)
                si = style_idx[key]
            cells.append([c.row - 1, c.column - 1, v, f, si, t])
    merges = [[m.min_row - 1, m.min_col - 1, m.max_row - 1, m.max_col - 1] for m in ws.merged_cells.ranges]
    widths = {}
    for letter, dim in ws.column_dimensions.items():
        if dim.width and dim.min and dim.max:
            for ci in range(dim.min, min(dim.max, cols) + 1):
                widths[str(ci - 1)] = _px_width(dim.width)
    heights = {str(r - 1): round(d.height * 96 / 72) for r, d in ws.row_dimensions.items() if d.height}
    return dict(name=name, revision=rev, rows=rows, cols=cols, cells=cells, styles=styles, merges=merges,
                colWidths=widths, rowHeights=heights, truncated=ws.max_row > MAX_ROWS or ws.max_column > MAX_COLS,
                frozen=ws.freeze_panes)


def current_wire(svc: WorkbookService, name: str):
    return read_sheet(svc, name)


# ------------------------------------------------------------------ structural operations
def _merges(ws):
    return [(m.min_row, m.min_col, m.max_row, m.max_col) for m in ws.merged_cells.ranges]


def _unmerge_all(ws):
    for rng in list(ws.merged_cells.ranges):
        ws.unmerge_cells(str(rng))


def _remerge(ws, merges):
    for r0, c0, r1, c1 in merges:
        if r1 > r0 or c1 > c0:
            ws.merge_cells(start_row=r0, start_column=c0, end_row=r1, end_column=c1)


def _shift_span(lo, hi, at, count):
    """Shift an inclusive [lo, hi] span for an insertion of ``count`` (>0) / deletion (<0) before ``at``."""
    if count > 0:
        if lo >= at:
            return lo + count, hi + count
        if hi >= at:
            return lo, hi + count
        return lo, hi
    n = -count
    end = at + n - 1
    def mp(x):
        return x if x < at else (at if x <= end else x - n)
    if lo >= at and hi <= end:
        return None
    nlo = lo if lo < at else (at if lo <= end else lo - n)
    nhi = hi if hi < at else (at - 1 if hi <= end else hi - n)
    return (nlo, nhi) if nhi >= nlo else None


def _structural(ws, op: dict):
    kind, at, count = op.get("op"), int(op.get("at", 0)) + 1, int(op.get("count", 1))
    if count < 1 or at < 1 or count > 5000:
        raise EditError("BAD_OPERATION", "Invalid row/column operation.", 400)
    merges = _merges(ws)
    _unmerge_all(ws)
    new = []
    if kind in ("insertRows", "deleteRows"):
        delta = count if kind == "insertRows" else -count
        heights = {r: d.height for r, d in ws.row_dimensions.items() if d.height}
        (ws.insert_rows(at, count) if delta > 0 else ws.delete_rows(at, count))
        for r in list(ws.row_dimensions.keys()):
            ws.row_dimensions[r].height = None
        for r, h in heights.items():
            m = _shift_span(r, r, at, delta)
            if m:
                ws.row_dimensions[m[0]].height = h
        for r0, c0, r1, c1 in merges:
            m = _shift_span(r0, r1, at, delta)
            if m:
                new.append((m[0], c0, m[1], c1))
    elif kind in ("insertCols", "deleteCols"):
        delta = count if kind == "insertCols" else -count
        widths = {}
        for _, d in list(ws.column_dimensions.items()):
            if d.width and d.min and d.max:
                for ci in range(d.min, d.max + 1):
                    widths[ci] = d.width
        (ws.insert_cols(at, count) if delta > 0 else ws.delete_cols(at, count))
        for k in list(ws.column_dimensions.keys()):
            del ws.column_dimensions[k]
        for ci, w in widths.items():
            m = _shift_span(ci, ci, at, delta)
            if m:
                ws.column_dimensions[get_column_letter(m[0])].width = w
        for r0, c0, r1, c1 in merges:
            m = _shift_span(c0, c1, at, delta)
            if m:
                new.append((r0, m[0], r1, m[1]))
    else:
        raise EditError("BAD_OPERATION", f"Unknown operation {kind!r}.", 400)
    _remerge(ws, new)


def _header_row_snapshot(ws) -> list:
    """Capture exact raw header row (row 1) values including case, spaces, and order."""
    return [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]


def _norm_header_eq(a, b) -> bool:
    """Exact comparison for locked headers (only treats None and empty string as equivalent)."""
    sa = "" if a is None else str(a)
    sb = "" if b is None else str(b)
    return sa == sb


# ------------------------------------------------------------------ applying a sheet
def _apply_sheet(ws, sh: dict, wv_sheet=None, stats=None) -> dict:
    """Make ``ws`` match the browser's view of the sheet.  Returns counts of what really changed."""
    is_template = not ws.title.startswith("_")
    structural = sh.get("structural") or []
    if is_template:
        for op in structural:
            kind = str(op.get("op") or "")
            if kind in ("insertCols", "deleteCols", "moveCols"):
                raise EditError(
                    "HEADERS_LOCKED",
                    f"Column structure in '{ws.title}' is permanently locked. Inserting, deleting, or moving columns is not allowed.",
                    422,
                )
            if kind in ("insertRows", "deleteRows"):
                at = op.get("at")
                if isinstance(at, int) and at <= 0:
                    raise EditError(
                        "HEADERS_LOCKED",
                        f"Row 1 (column header row) in '{ws.title}' is permanently locked and cannot be shifted or deleted.",
                        422,
                    )

    orig_headers = _header_row_snapshot(ws) if is_template else []
    changed = dict(cells=0, styles=0, merges=0, sizes=0, structural=len(structural))
    for op in structural:
        _structural(ws, op)
    rows, cols = int(sh.get("rows", 0)), int(sh.get("cols", 0))
    if rows > MAX_ROWS or cols > MAX_COLS:
        raise EditError("SHEET_TOO_LARGE", f"A worksheet may have at most {MAX_ROWS} rows and {MAX_COLS} columns.", 413)
    styles = sh.get("styles") or []
    incoming = {}
    for item in sh.get("cells") or []:
        r, c, v, f, si, t = (list(item) + [None] * 6)[:6]
        if not (isinstance(r, int) and isinstance(c, int) and 0 <= r < MAX_ROWS and 0 <= c < MAX_COLS):
            raise EditError("BAD_CELL", "Invalid cell coordinates.", 400)
        incoming[(r + 1, c + 1)] = (v, f, styles[si] if isinstance(si, int) and 0 <= si < len(styles) else {}, t)

    if is_template:
        # Strict row-1 immutability check BEFORE mutating any cell on the worksheet.
        max_h_col = max([len(orig_headers), ws.max_column] + [c for (r, c) in incoming if r == 1])
        for c in range(1, max_h_col + 1):
            old_v = orig_headers[c - 1] if c - 1 < len(orig_headers) else None
            if (1, c) in incoming:
                new_v, new_f, _, _ = incoming[(1, c)]
                effective_new = (new_f if new_f.startswith("=") else "=" + new_f) if new_f else new_v
                if not _norm_header_eq(old_v, effective_new):
                    raise EditError(
                        "HEADERS_LOCKED",
                        f"Column header at '{ws.title}' row 1, col {c} is permanently locked and cannot be edited, renamed, or cleared.",
                        422,
                    )
            elif old_v not in (None, ""):
                # Missing cell in payload must not wipe an existing template header.
                raise EditError(
                    "HEADERS_LOCKED",
                    f"Column header '{old_v}' at '{ws.title}' row 1, col {c} cannot be removed.",
                    422,
                )
    new_merges = {(m[0] + 1, m[1] + 1, m[2] + 1, m[3] + 1) for m in sh.get("merges") or []}
    cur_merges = set(_merges(ws))
    if new_merges != cur_merges:
        for rng in list(ws.merged_cells.ranges):
            if (rng.min_row, rng.min_col, rng.max_row, rng.max_col) not in new_merges:
                ws.unmerge_cells(str(rng))
        changed["merges"] = len(new_merges ^ cur_merges)
    kept = set(_merges(ws))
    inside = {}
    for r0, c0, r1, c1 in kept:
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                if (r, c) != (r0, c0):
                    inside[(r, c)] = True
    max_r = max([rows, ws.max_row] + [k[0] for k in incoming])
    max_c = max([cols, ws.max_column] + [k[1] for k in incoming])
    for r in range(1, max_r + 1):
        for c in range(1, max_c + 1):
            if (r, c) in inside:
                continue
            if (r, c) not in incoming and (r, c) not in ws._cells:      # nothing there, nothing sent
                continue
            cell = ws.cell(r, c)
            v, f, st, t = incoming.get((r, c), (None, None, {}, None))
            cur = cell.value
            cur_f = cur if isinstance(cur, str) and cur.startswith("=") else None
            if f:
                want = f if f.startswith("=") else "=" + f
                if cur_f != want:
                    cell.value = want
                    changed["cells"] += 1
            else:
                if cur_f:
                    cell.value = None if v in (None, "") else v
                    changed["cells"] += 1
                else:
                    cur_v, cur_t = _wire_value(cur)
                    if not (_eq_value(cur_v, v) and (cur_t == t or v in (None, "") or cur_t is None)):
                        if cur_t == "d" and t == "d":
                            pass
                        elif isinstance(cur, (dt.datetime, dt.date)) and isinstance(v, str) and cur.isoformat() == v:
                            pass
                        else:
                            cell.value = None if v in (None, "") else v
                            changed["cells"] += 1
            sw = style_wire(cell)
            if not _same_style(sw, st):
                if st or sw:
                    apply_style(cell, st)
                    changed["styles"] += 1
    for rng in new_merges - set(_merges(ws)):
        ws.merge_cells(start_row=rng[0], start_column=rng[1], end_row=rng[2], end_column=rng[3])
    # sizes (only when they really differ, so Excel's own width units stay untouched)
    cur_w = _col_widths(ws)
    exploded = False
    for k, px in (sh.get("colWidths") or {}).items():
        ci = int(k) + 1
        if abs(_px_width(cur_w.get(ci)) - px) > 1 and 20 <= px <= 1200:
            if not exploded:                                  # split Excel's grouped <col min..max> definitions
                for letter in list(ws.column_dimensions.keys()):
                    del ws.column_dimensions[letter]
                for idx, w in cur_w.items():
                    ws.column_dimensions[get_column_letter(idx)].width = w
                exploded = True
            ws.column_dimensions[get_column_letter(ci)].width = max(1.0, (px - 5) / 7)
            changed["sizes"] += 1
    for k, px in (sh.get("rowHeights") or {}).items():
        r = int(k) + 1
        cur = ws.row_dimensions[r].height if r in ws.row_dimensions else None
        pts = px * 72 / 96
        if (cur is None and abs(pts - 15) > 1) or (cur is not None and abs(cur - pts) > 1):
            if 4 <= pts <= 400:
                ws.row_dimensions[r].height = pts
                changed["sizes"] += 1
    return changed


def _validate_workbook(wb):
    for ws in wb.worksheets:
        if ws.title.startswith("_"):
            continue
        heads = {gen.norm_header(gen.clean(ws.cell(1, c).value)) for c in range(1, ws.max_column + 1)}
        for need in REQUIRED_HEADERS:
            if gen.norm_header(need) not in heads:
                raise EditError("MISSING_REQUIRED_COLUMN",
                                f"Sheet '{ws.title}' must keep a '{need}' column in row 1 (the Digital Twin needs it).", 422)


def save_changes(svc: WorkbookService, payload: dict, source="browser-editor") -> dict:
    sheets = payload.get("sheets")
    if not isinstance(sheets, list) or not sheets or len(sheets) > 100:
        raise EditError("BAD_REQUEST", "Provide the changed worksheets.", 400)
    for sh in sheets:
        if not isinstance(sh, dict):
            raise EditError("BAD_REQUEST", "Each worksheet entry must be an object.", 400)
        styles = sh.get("styles")
        if styles is not None and (not isinstance(styles, list) or any(not isinstance(s, dict) for s in styles)):
            raise EditError("INVALID_STYLE", f"Worksheet '{sh.get('name', '')}' has malformed styles array.", 422)
    names = [str(s.get("name", "")) for s in sheets]
    stats: dict = {}

    def mutate(wb):
        for sh in sheets:
            name = str(sh.get("name", ""))
            if name not in wb.sheetnames:
                raise EditError("NOT_FOUND", f"Worksheet '{name}' no longer exists. Reload the workbook.", 409)
            stats[name] = _apply_sheet(wb[name], sh)
        _validate_workbook(wb)
        if not any(v["cells"] + v["styles"] + v["merges"] + v["sizes"] + v["structural"] for v in stats.values()):
            raise _NoChange()
        return dict(sheets=stats)

    fv = {}
    for sh in sheets:
        fvals = {}
        for item in sh.get("cells") or []:
            r, c, v, f = (list(item) + [None] * 4)[:4]
            if f:
                fvals[f"{get_column_letter(c + 1)}{r + 1}"] = v
        if fvals:
            fv[str(sh["name"])] = fvals
    try:
        summary = svc.apply(mutate, expected_revision=payload.get("base_revision"), confirm=bool(payload.get("confirm")),
                            source=source, action="workbook.edit", formula_values=fv or None,
                            summary_text="Worksheet edited in the browser: " + ", ".join(names))
    except _NoChange:
        if payload.get("base_revision") and payload["base_revision"] != svc.revision():
            raise EditError("REVISION_CONFLICT", "The workbook was changed by someone else after you opened it.", 409,
                            current_revision=svc.revision(), your_revision=payload["base_revision"])
        return dict(changed=0, stats=stats, revision=svc.revision(), data_version=svc.store.get().version,
                    added=[], removed=[], warnings=[], status="unchanged")
    changed = sum(v["cells"] + v["styles"] + v["merges"] + v["sizes"] + v["structural"] for v in stats.values())
    return dict(summary, changed=changed, stats=stats)
