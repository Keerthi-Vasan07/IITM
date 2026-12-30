// Conversion between the server's sparse "wire" format (see backend/sheets.py) and Univer's workbook snapshot.
// Kept free of Univer imports so it can be unit-tested.

const BORDER_TO_UNIVER = { thin: 1, hair: 2, dotted: 3, dashed: 4, dashDot: 5, dashDotDot: 6, double: 7, medium: 8,
  mediumDashed: 9, mediumDashDot: 10, mediumDashDotDot: 11, slantDashDot: 12, thick: 13 };
const UNIVER_TO_BORDER = Object.fromEntries(Object.entries(BORDER_TO_UNIVER).map(([k, v]) => [v, k]));
const SIDE = { t: "t", r: "r", b: "b", l: "l" };
export const DEFAULT_ROW_H = 24;
export const DEFAULT_COL_W = 88;

export const styleToUniver = (s) => {
  const o = {};
  if (s.b) o.bl = 1;
  if (s.i) o.it = 1;
  if (s.u) o.ul = { s: 1 };
  if (s.st) o.st = { s: 1 };
  if (s.fs) o.fs = s.fs;
  if (s.fn) o.ff = s.fn;
  if (s.fc) o.cl = { rgb: s.fc };
  if (s.bg) o.bg = { rgb: s.bg };
  if (s.nf) o.n = { pattern: s.nf };
  if (s.ha) o.ht = { left: 1, center: 2, right: 3 }[s.ha];
  if (s.va) o.vt = { top: 1, middle: 2, bottom: 3 }[s.va];
  if (s.wr) o.tb = 3;
  if (s.bd) {
    o.bd = {};
    for (const [k, [style, color]] of Object.entries(s.bd)) o.bd[SIDE[k]] = { s: BORDER_TO_UNIVER[style] || 1, cl: { rgb: color } };
  }
  return o;
};

export const styleFromUniver = (u) => {
  if (!u) return {};
  const s = {};
  if (u.bl) s.b = 1;
  if (u.it) s.i = 1;
  if (u.ul && u.ul.s) s.u = 1;
  if (u.st && u.st.s) s.st = 1;
  if (u.fs && Math.abs(u.fs - 11) > 0.01) s.fs = u.fs;
  if (u.ff && u.ff !== "Calibri" && u.ff !== "Arial") s.fn = u.ff;
  if (u.cl && u.cl.rgb && u.cl.rgb.toUpperCase() !== "#000000") s.fc = u.cl.rgb.toUpperCase();
  if (u.bg && u.bg.rgb) s.bg = u.bg.rgb.toUpperCase();
  if (u.n && u.n.pattern && u.n.pattern !== "General") s.nf = u.n.pattern;
  if (u.ht) s.ha = { 1: "left", 2: "center", 3: "right" }[u.ht];
  if (u.vt) s.va = { 1: "top", 2: "middle", 3: "bottom" }[u.vt];
  if (u.tb === 3) s.wr = 1;
  if (u.bd) {
    const bd = {};
    for (const [k, v] of Object.entries(u.bd)) if (v && v.s) bd[k] = [UNIVER_TO_BORDER[v.s] || "thin", ((v.cl && v.cl.rgb) || "#000000").toUpperCase()];
    if (Object.keys(bd).length) s.bd = bd;
  }
  return s;
};

/** wire (server) -> Univer worksheet data. */
export function wireToSheet(wire, id) {
  const styles = {};
  const cellData = {};
  wire.styles.forEach((s, i) => { styles["s" + i] = styleToUniver(s); });
  for (const [r, c, v, f, si, t] of wire.cells) {
    const cell = {};
    if (f) { cell.f = f; if (v !== null && v !== undefined) cell.v = v; }
    else if (v !== null && v !== undefined) cell.v = v;
    if (t === "n") cell.t = 2; else if (t === "b") cell.t = 3; else if (v !== null && v !== undefined) cell.t = 1;
    if (si >= 0) cell.s = "s" + si;
    (cellData[r] || (cellData[r] = {}))[c] = cell;
  }
  const mergeData = wire.merges.map(([r0, c0, r1, c1]) => ({ startRow: r0, startColumn: c0, endRow: r1, endColumn: c1 }));
  const columnData = {};
  Object.entries(wire.colWidths || {}).forEach(([k, w]) => { columnData[k] = { w }; });
  const rowData = {};
  Object.entries(wire.rowHeights || {}).forEach(([k, h]) => { rowData[k] = { h }; });
  const sheet = {
    id, name: wire.name, rowCount: Math.max(wire.rows + 20, 60), columnCount: Math.max(wire.cols + 5, 26),
    cellData, mergeData, columnData, rowData, defaultRowHeight: DEFAULT_ROW_H, defaultColumnWidth: DEFAULT_COL_W,
  };
  if (wire.frozen) {
    const m = /^([A-Z]+)(\d+)$/.exec(wire.frozen);
    if (m) {
      const col = [...m[1]].reduce((a, ch) => a * 26 + ch.charCodeAt(0) - 64, 0) - 1;
      sheet.freeze = { xSplit: col, ySplit: parseInt(m[2], 10) - 1, startColumn: col, startRow: parseInt(m[2], 10) - 1 };
    }
  }
  return { sheet, styles };
}

const isEmpty = (v) => v === null || v === undefined || v === "";

/** Univer worksheet snapshot -> wire (what POST /api/workbook/save expects for one sheet). */
export function sheetToWire(name, snap, styleTable, { structural = [], sizedRows = null, sizedCols = null, origRows = {}, origCols = {} } = {}) {
  const styles = [];
  const idx = new Map();
  const cells = [];
  let maxR = 0, maxC = 0;
  for (const [rk, row] of Object.entries(snap.cellData || {})) {
    for (const [ck, cell] of Object.entries(row || {})) {
      if (!cell) continue;
      const r = +rk, c = +ck;
      let v = cell.v;
      const f = typeof cell.f === "string" && cell.f ? (cell.f.startsWith("=") ? cell.f : "=" + cell.f) : null;
      if (!f && cell.p && isEmpty(v)) v = (cell.p.body && cell.p.body.dataStream || "").replace(/\r\n?$/, "").replace(/\r/g, "\n");
      const raw = typeof cell.s === "string" ? styleTable[cell.s] : cell.s;
      const sd = styleFromUniver(raw);
      let si = -1;
      if (Object.keys(sd).length) {
        const key = JSON.stringify(sd, Object.keys(sd).sort());
        if (!idx.has(key)) { idx.set(key, styles.length); styles.push(sd); }
        si = idx.get(key);
      }
      if (isEmpty(v) && !f && si < 0) continue;
      let t = null;
      if (!isEmpty(v)) t = typeof v === "number" ? "n" : typeof v === "boolean" ? "b" : cell.t === 2 ? "n" : cell.t === 3 ? "b" : "s";
      if (t === "n" && typeof v === "string") v = Number(v);
      cells.push([r, c, isEmpty(v) ? null : v, f, si, t]);
      maxR = Math.max(maxR, r + 1); maxC = Math.max(maxC, c + 1);
    }
  }
  const merges = (snap.mergeData || []).map((m) => [m.startRow, m.startColumn, m.endRow, m.endColumn]);
  const all = structural.length > 0;
  const colWidths = {}, rowHeights = {};
  for (const [k, d] of Object.entries(snap.columnData || {})) {
    if (d && d.w && (all || (sizedCols && sizedCols.has(+k)) || k in origCols)) colWidths[k] = Math.round(d.w);
  }
  for (const [k, d] of Object.entries(snap.rowData || {})) {
    if (d && d.h && (all || (sizedRows && sizedRows.has(+k)) || k in origRows)) rowHeights[k] = Math.round(d.h);
  }
  return { name, rows: Math.max(maxR, 1), cols: Math.max(maxC, 1), cells, styles, merges, colWidths, rowHeights, structural };
}
