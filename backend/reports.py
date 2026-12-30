"""Downloadable reports: query results (Excel / PDF) and recorded activity (Excel / PDF).

A query report contains the query as understood by the engine (title, starting entity, filters, relationship
traversal, calculations, grouping, columns, sorting, limit), the query JSON (so it can be re-run), the execution
information and the *actual result rows* produced by ``engine.execute`` - never placeholder data.  Contact
fields are included as recorded.

The activity report lists events recorded in ``storage/audit.jsonl`` only; it states clearly that it is a log of
recorded events and not a reconstruction of history from the current workbook.
"""
from __future__ import annotations

import io
import json
import re
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from . import config

MAX_REPORT_ROWS = 20000
NAVY = "1F3A5F"
LIGHT = "EEF3F9"


# ------------------------------------------------------------------ spec -> readable text
_OPS = {"eq": "=", "ne": "≠", "gt": ">", "gte": "≥", "lt": "<", "lte": "≤", "contains": "contains", "starts_with": "starts with",
        "ends_with": "ends with", "between": "between", "in": "is one of", "not_in": "is not one of",
        "is_null": "is empty", "is_not_null": "is present"}


def _val(v):
    if isinstance(v, list):
        return ", ".join(str(x) for x in v)
    return str(v)


def describe_condition(c, depth=0) -> list[str]:
    if not isinstance(c, dict):
        return []
    pad = "  " * depth
    if "exists" in c:
        e = c["exists"]
        path = " → ".join(f"{s.get('direction', 'forward')} {s.get('relation', '?')}→{s.get('to', '?')}"
                          + (f" [{'; '.join(describe_condition(s['filter']))}]" if s.get("filter") else "") for s in e.get("path", []))
        lim = ""
        if "min_count" in e or "max_count" in e:
            lim = f" (count {e.get('min_count', 0 if 'max_count' in e else 1)}..{e.get('max_count', '∞')})"
        return [f"{pad}has related: {path}{lim}"]
    if "conditions" in c:
        op = str(c.get("op", "and")).upper()
        out = [f"{pad}{op}:"] if len(c["conditions"]) > 1 or op == "NOT" else []
        for sub in c["conditions"]:
            out += describe_condition(sub, depth + (1 if out else 0))
        return out
    f, op = c.get("field"), c.get("op")
    if op in ("is_null", "is_not_null"):
        return [f"{pad}{f} {_OPS.get(op, op)}"]
    return [f"{pad}{f} {_OPS.get(op, op)} {_val(c.get('value'))}"]


def describe_spec(spec: dict, schema: dict | None = None) -> dict:
    ents = (schema or {}).get("entities", {})

    def elabel(t):
        return ents.get(t, {}).get("label") or config.ENTITY_FILES.get(t, {}).get("label", t)

    src = spec.get("from", {})
    start = elabel(src.get("entity", "?"))
    sel = []
    if src.get("refs"):
        sel.append("records: " + ", ".join(map(str, src["refs"])))
    if src.get("ids"):
        sel.append("ids: " + ", ".join(map(str, src["ids"])))
    filters = describe_condition(spec["where"]) if spec.get("where") else []
    steps = []
    for s in spec.get("expand", []) or []:
        flt = f"  where {'; '.join(describe_condition(s['filter']))}" if s.get("filter") else ""
        steps.append(f"{s.get('alias', s.get('to', '?').lower())}: {s.get('from', 'previous')} "
                     f"{'←' if s.get('direction') == 'reverse' else '→'} {s.get('relation', '?')} → {elabel(s.get('to', '?'))}"
                     + (" (required)" if s.get("required") else "") + flt)
    gb = []
    for g in spec.get("group_by", []) or []:
        gb.append(g if isinstance(g, str) else f"{g.get('alias', 'subject')}.{g.get('field', '')}")
    calcs = []
    for m in spec.get("measures", []) or []:
        calcs.append(f"{m.get('label') or m.get('name') or m.get('fn')}: {m.get('fn')}({m.get('alias', 'subject')}"
                     + (f".{m['field']}" if m.get("field") else "") + ")"
                     + (f" where {'; '.join(describe_condition(m['filter']))}" if m.get("filter") else ""))
    cols = [(s if isinstance(s, str) else f"{s.get('alias', 'subject')}.{s.get('field', '')}") for s in spec.get("select", []) or []]
    ob = [f"{o.get('by')} {str(o.get('dir', 'asc')).upper()}" for o in spec.get("order_by", []) or []]
    having = describe_condition(spec["having"]) if spec.get("having") else []
    return dict(title=spec.get("title") or "Query report", start=start, start_filter=sel, filters=filters, steps=steps,
                group_by=gb, calculations=calcs, columns=cols, order_by=ob, limit=spec.get("limit"), having=having,
                rank=bool(spec.get("rank")), distinct=bool(spec.get("distinct")))


def _cells(result):
    cols = [c for c in result.get("columns", [])]
    rows = []
    for r in result.get("rows", []):
        rows.append([_flat(r.get(c["key"])) for c in cols])
    return cols, rows


def _flat(v):
    if isinstance(v, list):
        return ", ".join(str(x) for x in v)
    if isinstance(v, dict):
        return json.dumps(v, ensure_ascii=False)
    return v


def _meta_rows(name, spec, desc, result, generated, who="IITM Infrastructure Intelligence"):
    page = result.get("page", {})
    meta = result.get("meta", {})
    rows = [("Report", desc["title"]), ("Query name", name or desc["title"]), ("Generated", generated.strftime("%Y-%m-%d %H:%M:%S")),
            ("Data version", meta.get("data_version", "")), ("Starting entity", desc["start"]),
            ("Starting records", "; ".join(desc["start_filter"]) or "all records of this type"),
            ("Filters", "\n".join(desc["filters"]) or "none"),
            ("Relationship traversal", "\n".join(desc["steps"]) or "none"),
            ("Grouping", ", ".join(desc["group_by"]) or "none"),
            ("Calculations", "\n".join(desc["calculations"]) or "none"),
            ("Group filter (having)", "\n".join(desc["having"]) or "none"),
            ("Selected columns", ", ".join(desc["columns"]) or ("all result columns" if not desc["calculations"] else "grouping + calculations")),
            ("Sorting", ", ".join(desc["order_by"]) or "default (natural ID order)"),
            ("Limit", desc["limit"] if desc["limit"] else "none"),
            ("Result rows", f"{page.get('returned', len(result.get('rows', [])))} of {page.get('total_rows', '')}"),
            ("Execution time", f"{meta.get('elapsed_ms', '')} ms")]
    return rows


# ------------------------------------------------------------------ Excel
def _style_header(ws, row, ncols):
    thin = Side(style="thin", color="C9D3E0")
    for c in range(1, ncols + 1):
        cell = ws.cell(row, c)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=NAVY)
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        cell.border = Border(bottom=thin)


def query_xlsx(spec, result, name=None, schema=None, generated=None) -> bytes:
    generated = generated or datetime.now()
    desc = describe_spec(spec, schema)
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws["A1"] = desc["title"]
    ws["A1"].font = Font(bold=True, size=16, color=NAVY)
    ws["A2"] = "IITM Infrastructure Intelligence · query report"
    ws["A2"].font = Font(italic=True, color="5B6B7F")
    r = 4
    for k, v in _meta_rows(name, spec, desc, result, generated):
        ws.cell(r, 1, k).font = Font(bold=True)
        ws.cell(r, 1).fill = PatternFill("solid", fgColor=LIGHT)
        c = ws.cell(r, 2, v)
        c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.cell(r, 1).alignment = Alignment(vertical="top")
        r += 1
    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 100

    cols, rows = _cells(result)
    wr = wb.create_sheet("Results")
    for j, c in enumerate(cols, start=1):
        wr.cell(1, j, c["label"] + (f" ({c['unit']})" if c.get("unit") else ""))
    _style_header(wr, 1, len(cols))
    for i, row in enumerate(rows, start=2):
        for j, v in enumerate(row, start=1):
            wr.cell(i, j, v)
    for j, c in enumerate(cols, start=1):
        width = max([len(str(c["label"]))] + [len(str(rw[j - 1])) for rw in rows[:200] if rw[j - 1] is not None] + [8])
        wr.column_dimensions[get_column_letter(j)].width = min(48, width + 2)
    wr.freeze_panes = "A2"
    if cols and rows:
        wr.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{len(rows) + 1}"
    # totals for numeric measure columns (Excel formulas so they stay live)
    tot_row = len(rows) + 3
    wrote = False
    for j, c in enumerate(cols, start=1):
        if c.get("kind") == "measure" and c.get("type") == "number" and rows:
            col = get_column_letter(j)
            wr.cell(tot_row, j, f"=SUM({col}2:{col}{len(rows) + 1})").font = Font(bold=True)
            wrote = True
    if wrote:
        wr.cell(tot_row, 1, "Total of the rows above").font = Font(bold=True)
        wr.cell(tot_row + 1, 1, "Overall figures below count each record once; a record in several groups is counted once overall.").font = Font(italic=True, color="5B6B7F")

    if result.get("calculations"):
        wc = wb.create_sheet("Calculations")
        head = ["Calculation", "Function", "Value", "Unit", "Status", "Scope", "Included", "Excluded"]
        for j, h in enumerate(head, start=1):
            wc.cell(1, j, h)
        _style_header(wc, 1, len(head))
        for i, c in enumerate(result["calculations"], start=2):
            for j, v in enumerate([c.get("label"), c.get("fn"), c.get("value"), c.get("unit"), c.get("status"), c.get("scope"),
                                   c.get("n_included"), c.get("n_excluded")], start=1):
                wc.cell(i, j, v).alignment = Alignment(wrap_text=True, vertical="top")
        wc.column_dimensions["A"].width = 38
        wc.column_dimensions["F"].width = 80
    wq = wb.create_sheet("Query definition")
    wq["A1"] = "Query JSON - paste into the Advanced Query Builder (or POST to /api/query/execute) to reproduce this report"
    wq["A1"].font = Font(bold=True)
    for i, line in enumerate(json.dumps(spec, indent=2, ensure_ascii=False).splitlines(), start=3):
        wq.cell(i, 1, line).font = Font(name="Consolas", size=10)
    wq.column_dimensions["A"].width = 120
    if result.get("warnings"):
        ww = wb.create_sheet("Warnings")
        for i, w in enumerate(result["warnings"], start=1):
            ww.cell(i, 1, w.get("message") if isinstance(w, dict) else str(w))
        ww.column_dimensions["A"].width = 120
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ------------------------------------------------------------------ PDF
def _pdf_doc(buf, title):
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.platypus import SimpleDocTemplate
    return SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=28, rightMargin=28, topMargin=34, bottomMargin=34,
                             title=title, author="IITM Infrastructure Intelligence")


def _para(text, style):
    from reportlab.platypus import Paragraph
    from xml.sax.saxutils import escape
    return Paragraph(escape(str(text if text is not None else "")).replace("\n", "<br/>"), style)


def _footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColorRGB(0.35, 0.4, 0.5)
    canvas.drawString(28, 18, "IITM Infrastructure Intelligence")
    canvas.drawRightString(doc.pagesize[0] - 28, 18, f"Page {doc.page}")
    canvas.restoreState()


def _table(data, widths, repeat=1, font=7.5):
    from reportlab.lib import colors
    from reportlab.platypus import Table, TableStyle
    t = Table(data, colWidths=widths, repeatRows=repeat)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#" + NAVY)), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                           ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), font),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"), ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#C9D3E0")),
                           ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#" + LIGHT)]),
                           ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]))
    return t


def query_pdf(spec, result, name=None, schema=None, generated=None) -> bytes:
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.platypus import PageBreak, Paragraph, Spacer, Preformatted
    generated = generated or datetime.now()
    desc = describe_spec(spec, schema)
    ss = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=8.5, leading=11)
    small = ParagraphStyle("s", parent=body, fontSize=7, leading=8.6)
    h1 = ParagraphStyle("h1", parent=ss["Title"], fontSize=18, textColor="#" + NAVY, alignment=0)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=11, textColor="#" + NAVY, spaceBefore=8)
    buf = io.BytesIO()
    doc = _pdf_doc(buf, desc["title"])
    st = [Paragraph(_esc(desc["title"]), h1), Paragraph("IITM Infrastructure Intelligence · query report", body), Spacer(1, 6)]
    meta = [[_para(k, small), _para(v, small)] for k, v in _meta_rows(name, spec, desc, result, generated)]
    t = _table([["Item", "Value"]] + meta, [130, 640], font=8)
    st += [t, Paragraph("Result", h2)]
    cols, rows = _cells(result)
    over = len(rows) > MAX_REPORT_ROWS
    rows = rows[:MAX_REPORT_ROWS]
    avail = 770
    if cols:
        weights = []
        for j, c in enumerate(cols):
            lens = [len(str(c["label"]))] + [min(40, len(str(r[j]))) for r in rows[:150] if r[j] is not None]
            weights.append(max(6, min(40, max(lens))))
        scale = avail / sum(weights)
        widths = [w * scale for w in weights]
        data = [[_para(c["label"] + (f" ({c['unit']})" if c.get("unit") else ""), small) for c in cols]]
        data += [[_para(v if v is not None else "", small) for v in r] for r in rows]
        st.append(_table(data, widths, font=7))
    else:
        st.append(Paragraph("No result columns.", body))
    if not rows:
        st.append(Paragraph("The query returned no rows.", body))
    if over:
        st.append(Paragraph(f"Showing the first {MAX_REPORT_ROWS} rows.", body))
    if result.get("calculations"):
        st.append(Paragraph("Calculations and totals", h2))
        data = [["Calculation", "Value", "Unit", "Status", "Scope"]]
        for c in result["calculations"]:
            data.append([_para(c.get("label"), small), _para(c.get("value"), small), _para(c.get("unit") or "", small),
                         _para(f"{c.get('status')} ({c.get('n_included')} included, {c.get('n_excluded')} excluded)", small),
                         _para(c.get("scope"), small)])
        st.append(_table(data, [150, 60, 40, 110, 410], font=7))
    st += [Paragraph("Query definition (reproducible)", h2),
           Preformatted(json.dumps(spec, indent=1, ensure_ascii=False), ParagraphStyle("c", fontName="Courier", fontSize=6.5, leading=7.6))]
    doc.build(st, onFirstPage=_footer, onLaterPages=_footer)
    return buf.getvalue()


def _esc(s):
    from xml.sax.saxutils import escape
    return escape(str(s))


# ------------------------------------------------------------------ activity (audit) reports
def _activity_rows(events):
    out = []
    for e in events:
        ent = e.get("entity") or {}
        out.append([e["ts"].replace("T", " ")[:19], e["source"], e["action"], ent.get("type", ""), ent.get("display", ""), e["summary"]])
    return out


ACTIVITY_COLS = ["Time (UTC)", "Source", "Action", "Entity type", "Entity", "Summary"]
ACTIVITY_NOTE = ("This report lists events the application recorded in its audit log. It is not reconstructed from the current workbook; "
                 "changes made before the audit log existed, or by tools that bypass the application and the watcher, are not listed.")


def activity_xlsx(events, filters: dict | None = None, generated=None) -> bytes:
    generated = generated or datetime.now()
    wb = Workbook()
    ws = wb.active
    ws.title = "Activity"
    for j, h in enumerate(ACTIVITY_COLS, start=1):
        ws.cell(1, j, h)
    _style_header(ws, 1, len(ACTIVITY_COLS))
    for i, row in enumerate(_activity_rows(events), start=2):
        for j, v in enumerate(row, start=1):
            ws.cell(i, j, v).alignment = Alignment(wrap_text=True, vertical="top")
    for j, w in enumerate([20, 18, 24, 14, 26, 90], start=1):
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.freeze_panes = "A2"
    ws2 = wb.create_sheet("About")
    for i, (k, v) in enumerate([("Report", "Infrastructure activity (recorded events)"), ("Generated", generated.strftime("%Y-%m-%d %H:%M:%S")),
                                ("Events", len(events)), ("Filters", json.dumps(filters or {})), ("Note", ACTIVITY_NOTE)], start=1):
        ws2.cell(i, 1, k).font = Font(bold=True)
        ws2.cell(i, 2, v).alignment = Alignment(wrap_text=True)
    ws2.column_dimensions["A"].width = 16
    ws2.column_dimensions["B"].width = 110
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def activity_pdf(events, filters: dict | None = None, generated=None) -> bytes:
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.platypus import Paragraph, Spacer
    generated = generated or datetime.now()
    ss = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=8.5, leading=11)
    small = ParagraphStyle("s", parent=body, fontSize=7, leading=8.6)
    h1 = ParagraphStyle("h1", parent=ss["Title"], fontSize=18, textColor="#" + NAVY, alignment=0)
    buf = io.BytesIO()
    doc = _pdf_doc(buf, "Infrastructure activity")
    st = [Paragraph("Infrastructure activity (recorded events)", h1),
          Paragraph(f"Generated {generated.strftime('%Y-%m-%d %H:%M:%S')} · {len(events)} event(s) · filters: {_esc(json.dumps(filters or {}))}", body),
          Paragraph(_esc(ACTIVITY_NOTE), body), Spacer(1, 8)]
    data = [ACTIVITY_COLS] + [[_para(v, small) for v in r] for r in _activity_rows(events)]
    st.append(_table(data, [85, 80, 95, 60, 110, 340], font=7))
    if not events:
        st.append(Paragraph("No events were recorded for these filters.", body))
    doc.build(st, onFirstPage=_footer, onLaterPages=_footer)
    return buf.getvalue()


def safe_filename(name: str, ext: str) -> str:
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", name or "report").strip("_")[:60] or "report"
    return f"{base}_{datetime.now().strftime('%Y%m%d-%H%M')}.{ext}"
