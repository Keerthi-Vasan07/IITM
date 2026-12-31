import React, { useCallback, useEffect, useRef, useState } from "react";
import { createUniver, LocaleType, mergeLocales } from "@univerjs/presets";
import { UniverSheetsCorePreset } from "@univerjs/preset-sheets-core";
import sheetsCoreEnUS from "@univerjs/preset-sheets-core/locales/en-US";
import { UniverSheetsFilterPreset } from "@univerjs/preset-sheets-filter";
import sheetsFilterEnUS from "@univerjs/preset-sheets-filter/locales/en-US";
import { UniverSheetsFindReplacePreset } from "@univerjs/preset-sheets-find-replace";
import sheetsFindReplaceEnUS from "@univerjs/preset-sheets-find-replace/locales/en-US";
import "@univerjs/preset-sheets-core/lib/index.css";
import "@univerjs/preset-sheets-filter/lib/index.css";
import "@univerjs/preset-sheets-find-replace/lib/index.css";
import { api } from "../api.js";
import { onServerEvent } from "../events.js";
import { sheetToWire, wireToSheet } from "./univerWire.js";

const STRUCT = {
  "sheet.mutation.insert-row": ["insertRows", "startRow", "endRow"],
  "sheet.mutation.remove-row": ["deleteRows", "startRow", "endRow"],
  "sheet.mutation.insert-col": ["insertCols", "startColumn", "endColumn"],
  "sheet.mutation.remove-col": ["deleteCols", "startColumn", "endColumn"],
};
const CONTENT = new Set([
  "sheet.mutation.set-range-values", "sheet.mutation.move-range", "sheet.mutation.add-worksheet-merge", "sheet.mutation.remove-worksheet-merge",
  "sheet.mutation.set-worksheet-row-height", "sheet.mutation.set-worksheet-col-width", "sheet.mutation.set-worksheet-row-is-auto-height",
  ...Object.keys(STRUCT),
]);

/** Pick readable dark or light text for an exact #RRGGBB background without altering the background color. */
function contrastText(hex) {
  if (!hex || typeof hex !== "string") return undefined;
  const h = hex.replace("#", "").trim();
  if (!/^[0-9a-fA-F]{6}$/.test(h)) return undefined;
  const r = parseInt(h.slice(0, 2), 16) / 255;
  const g = parseInt(h.slice(2, 4), 16) / 255;
  const b = parseInt(h.slice(4, 6), 16) / 255;
  const lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;
  return lum > 0.56 ? "#111827" : "#ffffff";
}

export default function WorkbookEditor({ canEdit }) {
  const host = useRef(null);
  const univer = useRef(null);       // { univerAPI, dispose }
  const track = useRef({});          // per sheet: { structural: [], rows: Set, cols: Set }
  const wires = useRef({});          // sheet -> wire as loaded (orig sizes)
  const dirtySet = useRef(new Set());
  const loading = useRef(true);
  const revision = useRef(null);
  const [meta, setMeta] = useState(null);
  const [zones, setZones] = useState([]);
  const [zoneFilter, setZoneFilter] = useState("ALL");
  const [active, setActive] = useState(null);
  const [dirty, setDirty] = useState([]);
  const [status, setStatus] = useState({ kind: "info", text: "Loading workbook…" });
  const [conflict, setConflict] = useState(null);
  const [external, setExternal] = useState(false);
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState(null);       // { mode: 'new' | 'rename', name, total_u, zone_id }
  const [dragSheet, setDragSheet] = useState(null);
  const [dragOverSheet, setDragOverSheet] = useState(null);

  const loadZones = useCallback(async () => {
    try {
      const zres = await api.zones();
      const list = Array.isArray(zres?.zones) ? zres.zones : [];
      setZones(list);
      setZoneFilter((cur) => (cur === "ALL" || list.some((z) => z.id === cur) ? cur : "ALL"));
      return list;
    } catch {
      return [];
    }
  }, []);

  const refreshTimer = useRef(null);
  const refreshSheetMeta = useCallback(() => {
    if (refreshTimer.current) clearTimeout(refreshTimer.current);
    refreshTimer.current = setTimeout(async () => {
      refreshTimer.current = null;
      try {
        const [wb] = await Promise.all([api.workbook(), loadZones()]);
        setMeta((prev) => (prev ? { ...prev, sheets: wb.sheets } : wb));
      } catch { /* ignore transient sync error */ }
    }, 120);
  }, [loadZones]);
  useEffect(() => () => { if (refreshTimer.current) clearTimeout(refreshTimer.current); }, []);

  const markDirty = useCallback((sheet) => {
    if (loading.current || !sheet) return;
    dirtySet.current.add(sheet);
    setDirty([...dirtySet.current]);
  }, []);

  const teardown = useCallback(() => {
    if (univer.current) { try { univer.current.dispose(); } catch { /* already gone */ } univer.current = null; }
    if (host.current) host.current.innerHTML = "";
  }, []);

  const load = useCallback(async (keep) => {
    loading.current = true;
    setStatus({ kind: "info", text: "Loading workbook…" });
    setConflict(null); setExternal(false);
    try {
      const [wb] = await Promise.all([api.workbook(), loadZones()]);
      const visible = wb.sheets.filter((s) => !s.hidden);
      const loaded = await Promise.all(visible.map((s) => api.sheet(s.name)));
      teardown();
      revision.current = wb.revision;
      wires.current = {}; track.current = {}; dirtySet.current = new Set(); setDirty([]);
      const sheets = {}, styles = {}, order = [];
      loaded.forEach((w) => {
        wires.current[w.name] = w;
        track.current[w.name] = { structural: [], rows: new Set(), cols: new Set() };
        const { sheet, styles: st } = wireToSheet(w, w.name);
        sheets[w.name] = sheet; Object.assign(styles, Object.fromEntries(Object.entries(st).map(([k, v]) => [w.name + ":" + k, v])));
        sheet.cellData && Object.values(sheet.cellData).forEach((row) => Object.values(row).forEach((c) => { if (c.s) c.s = w.name + ":" + c.s; }));
        order.push(w.name);
      });
      const { univerAPI, univer: u } = createUniver({
        locale: LocaleType.EN_US,
        locales: { [LocaleType.EN_US]: mergeLocales(sheetsCoreEnUS, sheetsFilterEnUS, sheetsFindReplaceEnUS) },
        presets: [UniverSheetsCorePreset({ container: host.current, footer: false }), UniverSheetsFilterPreset(), UniverSheetsFindReplacePreset()],
      });
      univerAPI.createWorkbook({ id: "workbook", name: wb.workbook, sheetOrder: order, sheets, styles, appVersion: "3.0.0-alpha", locale: LocaleType.EN_US });
      window.__iitmSheets = univerAPI;                    // handle for end-to-end tests
      univer.current = { univerAPI, dispose: () => u.dispose() };

      // Permanently lock row 0 (column headers) and all column structure operations.
      const BLOCKED_COL_RE = /(insert|remove|delete|move|hide|swap).*(col|column)/i;
      const notifyLocked = (msg) => {
        setStatus({ kind: "error", text: msg });
      };
      const rangeTouchesHeader = (rng) => {
        if (!rng || typeof rng !== "object") return false;
        const sr = rng.startRow;
        if (typeof sr === "number" && sr === 0) return true;
        return false;
      };
      const paramsTouchHeader = (p) => {
        if (!p || typeof p !== "object") return false;
        if (rangeTouchesHeader(p.range) || rangeTouchesHeader(p.toRange) || rangeTouchesHeader(p.fromRange)) return true;
        if (Array.isArray(p.ranges) && p.ranges.some(rangeTouchesHeader)) return true;
        if (p.cellValue && typeof p.cellValue === "object" && Object.prototype.hasOwnProperty.call(p.cellValue, "0")) return true;
        if (typeof p.startRow === "number" && p.startRow === 0) return true;
        return false;
      };
      const activeIsTemplate = (p) => {
        const sn = p?.subUnitId || univerAPI.getActiveWorkbook()?.getActiveSheet()?.getSheetName() || "";
        return !String(sn).startsWith("_");
      };
      if (univerAPI.Event.BeforeCommandExecute) {
        univerAPI.addEvent(univerAPI.Event.BeforeCommandExecute, (ev) => {
          const cid = String(ev?.id || "");
          const p = ev?.params || {};
          if (loading.current || !activeIsTemplate(p)) return;

          // 1. Block all column insertion, deletion, moving, hiding, or reordering.
          if (BLOCKED_COL_RE.test(cid) && (cid.startsWith("sheet.command.") || cid.startsWith("sheet.mutation.") || cid.startsWith("sheet.operation."))) {
            ev.cancel = true;
            notifyLocked("Column structure is locked. Inserting, deleting, or rearranging columns is not allowed.");
            return;
          }

          // 2. Block inserting or deleting row 0 (header row).
          if ((cid.includes("insert-row") || cid.includes("remove-row") || cid.includes("move-rows")) && paramsTouchHeader(p)) {
            ev.cancel = true;
            notifyLocked("Row 1 (column header row) is locked and cannot be moved or deleted.");
            return;
          }

          // 3. Block editing, pasting, clearing, moving, or replacing values in row 0.
          const isEditCmd =
            cid === "sheet.mutation.set-range-values" ||
            cid === "sheet.command.set-range-values" ||
            cid === "sheet.command.clear-selection-content" ||
            cid === "sheet.command.clear-selection-all" ||
            cid === "sheet.command.clear-selection-format" ||
            cid === "sheet.command.paste" ||
            cid === "sheet.command.cut" ||
            cid === "sheet.command.auto-fill" ||
            cid === "sheet.mutation.move-range" ||
            cid === "sheet.operation.set-cell-edit-visible";
          if (isEditCmd) {
            if (paramsTouchHeader(p)) {
              ev.cancel = true;
              notifyLocked("Column headers (row 1) are permanently locked and cannot be edited.");
              return;
            }
            // Some commands (paste/clear/cut/start-edit) act on the current active selection rather than p.range.
            if (
              cid === "sheet.command.paste" ||
              cid === "sheet.command.cut" ||
              cid === "sheet.command.clear-selection-content" ||
              cid === "sheet.command.clear-selection-all" ||
              cid === "sheet.operation.set-cell-edit-visible"
            ) {
              try {
                const sel = univerAPI.getActiveWorkbook()?.getActiveSheet()?.getSelection?.();
                const ar = sel?.getActiveRange?.()?.getRange?.();
                if (rangeTouchesHeader(ar)) {
                  if (cid === "sheet.operation.set-cell-edit-visible" && p.visible === false) return;
                  ev.cancel = true;
                  notifyLocked("Column headers (row 1) are permanently locked and cannot be edited.");
                }
              } catch { /* ignore selection probe errors */ }
            }
          }
        });
      }

      univerAPI.addEvent(univerAPI.Event.CommandExecuted, (cmd) => {
        const p = cmd.params || {};
        if (!CONTENT.has(cmd.id)) return;
        const sheet = p.subUnitId || (univerAPI.getActiveWorkbook()?.getActiveSheet()?.getSheetName());
        const t = track.current[sheet];
        if (!t || loading.current) return;
        if (STRUCT[cmd.id]) {
          const [op, lo, hi] = STRUCT[cmd.id];
          const r = p.range || {};
          t.structural.push({ op, at: r[lo], count: r[hi] - r[lo] + 1 });
        }
        if (cmd.id === "sheet.mutation.set-worksheet-row-height" && p.ranges) p.ranges.forEach((r) => { for (let i = r.startRow; i <= r.endRow; i++) t.rows.add(i); });
        if (cmd.id === "sheet.mutation.set-worksheet-col-width" && p.ranges) p.ranges.forEach((r) => { for (let i = r.startColumn; i <= r.endColumn; i++) t.cols.add(i); });
        markDirty(sheet);
      });
      const first = (keep && order.includes(keep)) ? keep : order[0];
      setMeta({ ...wb, sheets: wb.sheets });
      setActive(first);
      if (first) { const s = univerAPI.getActiveWorkbook().getSheetByName(first); s && univerAPI.getActiveWorkbook().setActiveSheet(s); }
      // Univer's own start-up commands are ignored for a moment; say "Loaded" only once edits are tracked again,
      // so an edit made right after the status appears can never be silently dropped.
      setTimeout(() => { loading.current = false; setStatus({ kind: "ok", text: `Loaded ${wb.workbook} · revision ${wb.revision}` }); }, 1200);
    } catch (e) {
      loading.current = false;
      setStatus({ kind: "error", text: e.message });
    }
  }, [markDirty, teardown]);

  useEffect(() => { load(); return teardown; }, [load, teardown]);

  // live updates: external Excel save / other users' edits / 3D zone changes arrive through the event stream
  const dirtyRef = useRef(dirty);
  dirtyRef.current = dirty;
  useEffect(() => onServerEvent((ev) => {
    if (ev.kind === "layout_changed") {
      if (ev.zone_updates && typeof ev.zone_updates === "object") {
        setMeta((prev) => {
          if (!prev?.sheets) return prev;
          const nextSheets = prev.sheets.map((s) => {
            const upd = s.rac_id ? ev.zone_updates[s.rac_id] : undefined;
            if (!upd) return s;
            return {
              ...s,
              zone_id: upd.zone_id ?? null,
              zone_name: upd.zone_name ?? null,
              zone_color: upd.zone_color ?? null,
            };
          });
          return { ...prev, sheets: nextSheets };
        });
        return;
      }
      refreshSheetMeta();
      return;
    }
    if (ev.kind !== "data_changed" || !ev.revision || ev.revision === revision.current) return;
    if (dirtyRef.current.length) setExternal(true);
    else load(activeRef.current);
  }), [load, refreshSheetMeta]);
  const activeRef = useRef(active);
  activeRef.current = active;

  const select = (name) => {
    const wbk = univer.current?.univerAPI.getActiveWorkbook();
    const s = wbk?.getSheetByName(name);
    if (s) { wbk.setActiveSheet(s); setActive(name); }
  };

  const save = async () => {
    const api_ = univer.current?.univerAPI;
    if (!api_) return;
    setBusy(true); setStatus({ kind: "info", text: "Saving to dataset workbook…" });
    try {
      const snap = api_.getActiveWorkbook().save();
      const sheets = [...dirtySet.current].map((name) => {
        const sid = Object.keys(snap.sheets).find((k) => snap.sheets[k].name === name) || name;
        const t = track.current[name];
        const o = wires.current[name] || {};
        return sheetToWire(name, snap.sheets[sid], snap.styles || {}, { structural: t.structural, sizedRows: t.rows, sizedCols: t.cols,
          origRows: o.rowHeights || {}, origCols: o.colWidths || {} });
      });
      const res = await api.saveWorkbook({ sheets, base_revision: revision.current });
      const baseMsg = res.status === "unchanged" ? "No changes to write." : `Saved ${res.changed} change(s) to the workbook · revision ${res.revision}`;
      if (Array.isArray(res.unplaced_racs) && res.unplaced_racs.length > 0) {
        const names = res.unplaced_racs.map((u) => u.sheet).join(", ");
        setStatus({ kind: "error", text: `${baseMsg} · ${names} moved to Unplaced RACs — place in 3D Digital Twin to confirm new zone.` });
      } else {
        setStatus({ kind: "ok", text: baseMsg });
      }
      await load(active);
    } catch (e) {
      if (e.status === 409 || e.code === "REVISION_CONFLICT") { setConflict(e.message); setStatus({ kind: "error", text: "Save refused: " + e.message }); }
      else setStatus({ kind: "error", text: (e.payload && e.payload.code ? e.payload.code + ": " : "") + e.message });
    } finally { setBusy(false); }
  };

  const guard = (fn) => () => {
    if (dirtySet.current.size && !window.confirm("You have unsaved changes. Discard them and continue?")) return;
    fn();
  };

  const run = async (fn, ok) => {
    setBusy(true);
    try { const r = await fn(); setStatus({ kind: "ok", text: ok(r) }); return r; }
    catch (e) { setStatus({ kind: "error", text: e.message }); }
    finally { setBusy(false); }
  };

  const openNewForm = async () => {
    const list = await loadZones();
    setForm({ mode: "new", name: "", total_u: 42, zone_id: list[0]?.id || "" });
  };

  const submitForm = async (ev) => {
    ev.preventDefault();
    if (form.mode === "new") {
      if (!zones.length) {
        setStatus({ kind: "error", text: "Please create a zone in the 3D Digital Twin first before adding a RAC worksheet." });
        return;
      }
      if (!form.zone_id) {
        setStatus({ kind: "error", text: "Please select an existing 3D zone for this RAC." });
        return;
      }
      const selectedZone = zones.find((z) => z.id === form.zone_id);
      const r = await run(
        () => api.createSheet(form.name.trim(), Number(form.total_u) || 42, revision.current, form.zone_id),
        () => `Created worksheet ${form.name.trim()} linked to zone "${selectedZone?.name || form.zone_id}" — listed as an unplaced RAC in the 3D twin.`,
      );
      if (r) { setForm(null); await load(form.name.trim()); }
    } else {
      const r = await run(() => api.renameSheet(active, form.name.trim(), revision.current), () => `Renamed ${active} to ${form.name}. The RAC keeps its identity.`);
      if (r) { setForm(null); await load(form.name.trim()); }
    }
  };

  const remove = async () => {
    if (!window.confirm(`Delete worksheet "${active}"?\n\nThe RAC is archived, not destroyed: a copy of the sheet is stored in storage/archive and can be restored, and its 3D position is kept.`)) return;
    const r = await run(() => api.deleteSheet(active), () => `Archived and removed worksheet ${active}.`);
    if (r) await load();
  };

  const handleDropSheet = async (targetName) => {
    const fromName = dragSheet;
    setDragSheet(null);
    setDragOverSheet(null);
    if (!fromName || !targetName || fromName === targetName || !meta?.sheets) return;
    const prevSheets = meta.sheets;
    const visible = prevSheets.filter((s) => !s.hidden);
    const hidden = prevSheets.filter((s) => s.hidden);
    const fromIdx = visible.findIndex((s) => s.name === fromName);
    const toIdx = visible.findIndex((s) => s.name === targetName);
    if (fromIdx < 0 || toIdx < 0) return;
    const nextVisible = [...visible];
    const [moved] = nextVisible.splice(fromIdx, 1);
    nextVisible.splice(toIdx, 0, moved);
    const nextSheets = [...nextVisible, ...hidden];
    setMeta({ ...meta, sheets: nextSheets });
    try {
      await api.reorderSheets(nextSheets.map((s) => s.name));
      setStatus({ kind: "ok", text: `Updated tab order (${fromName} moved).` });
    } catch (e) {
      setMeta({ ...meta, sheets: prevSheets });
      setStatus({ kind: "error", text: `Could not save tab order: ${e.message}` });
    }
  };

  const zoneById = new Map(zones.map((z) => [z.id, z]));
  const visibleSheets = (meta ? meta.sheets : []).filter((s) => !s.hidden);
  const filteredSheets = zoneFilter === "ALL"
    ? visibleSheets
    : visibleSheets.filter((s) => s.zone_id === zoneFilter);
  const activeSheet = visibleSheets.find((s) => s.name === active);
  const activeZone = activeSheet?.zone_id ? zoneById.get(activeSheet.zone_id) : null;
  const activeZoneName = activeZone?.name || activeSheet?.zone_name || null;
  const activeZoneColor = activeZone?.fill_color || activeSheet?.zone_color || null;
  const cls = { ok: "badge blue", info: "badge grey", error: "badge amber" }[status.kind];
  return (
    <div className="stack" style={{ gap: 8 }}>
      <div className="row" style={{ alignItems: "center", flexWrap: "wrap", gap: 8 }}>
        <b>{meta ? meta.workbook : "Workbook"}</b>
        <span className={cls} role="status">{status.text}</span>
        <span className="badge grey" title="Row 1 column headers and column order are permanently locked">Headers locked</span>
        {activeSheet && !activeSheet.meta && (
          <span
            className="badge"
            title={activeZoneName ? `Synced from 3D Digital Twin (${activeZoneColor})` : "Not inside any 3D zone"}
            style={activeZoneColor ? { backgroundColor: activeZoneColor, color: contrastText(activeZoneColor), border: "1px solid rgba(0,0,0,0.15)" } : { background: "#f1f5f9", color: "#475569", border: "1px solid #cbd5e1" }}
          >
            {activeZoneName ? `Zone: ${activeZoneName}` : "Zone: Unassigned"}
          </span>
        )}
        {dirty.length > 0 && <span className="badge amber">Unsaved changes in {dirty.join(", ")}</span>}
        <span className="spacer" style={{ flex: 1 }} />
        <button className="btn primary" disabled={!canEdit || busy || !dirty.length} onClick={save}>Save to workbook</button>
        <button className="btn" disabled={busy} onClick={guard(() => load(active))}>Reload</button>
      </div>
      {!canEdit && <div className="notice">Editing is off. Enter the edit token in Settings to save; you can still browse the workbook.</div>}
      {conflict && <div className="notice" role="alert">{conflict} <button className="btn sm" onClick={() => load(active)}>Reload latest (discard my changes)</button></div>}
      {external && !conflict && <div className="notice" role="alert">The workbook changed outside this editor (Excel or another user). <button className="btn sm" onClick={() => load(active)}>Reload latest (discard my changes)</button> or keep editing and save to see whether it conflicts.</div>}
      <div className="row" role="group" aria-label="Filter worksheets by zone" style={{ flexWrap: "wrap", gap: 4, alignItems: "center" }}>
        <span className="small muted" style={{ marginRight: 4 }}>Zone filter:</span>
        <button
          type="button"
          className={"btn sm" + (zoneFilter === "ALL" ? " primary" : "")}
          aria-pressed={zoneFilter === "ALL"}
          onClick={() => setZoneFilter("ALL")}
        >
          ALL ({visibleSheets.length})
        </button>
        {zones.map((z) => {
          const isSel = zoneFilter === z.id;
          const cnt = visibleSheets.filter((s) => s.zone_id === z.id).length;
          return (
            <button
              key={z.id}
              type="button"
              className="btn sm"
              aria-pressed={isSel}
              onClick={() => setZoneFilter(z.id)}
              title={`Show only RAC worksheets in ${z.name} (${z.fill_color})`}
              style={{
                backgroundColor: z.fill_color,
                color: contrastText(z.fill_color),
                borderColor: isSel ? "#111827" : z.fill_color,
                boxShadow: isSel ? "0 0 0 2px #111827" : undefined,
                fontWeight: isSel ? 700 : 500,
                opacity: isSel || zoneFilter === "ALL" ? 1 : 0.72,
              }}
            >
              {z.name} ({cnt})
            </button>
          );
        })}
      </div>
      <div className="row" role="tablist" aria-label="Worksheets" style={{ flexWrap: "wrap", gap: 4, alignItems: "center" }}>
        {filteredSheets.length === 0 && (
          <span className="small muted" style={{ padding: "4px 6px" }}>No RAC worksheets are currently assigned to this zone.</span>
        )}
        {filteredSheets.map((s) => {
          const n = s.name;
          const z = s.zone_id ? zoneById.get(s.zone_id) : null;
          const zColor = z?.fill_color || s.zone_color || null;
          const zName = z?.name || s.zone_name || null;
          const isAct = n === active;
          const isOver = dragOverSheet === n && dragSheet && dragSheet !== n;
          const tabStyle = zColor
            ? {
                backgroundColor: zColor,
                color: contrastText(zColor),
                borderColor: isAct ? "#111827" : zColor,
                boxShadow: isAct ? "0 0 0 2px #111827" : isOver ? "0 0 0 2px #2563eb" : undefined,
                fontWeight: isAct ? 700 : 500,
                cursor: canEdit && !busy ? "grab" : "pointer",
                opacity: dragSheet === n ? 0.55 : 1,
                outline: isOver ? "2px dashed #2563eb" : undefined,
                outlineOffset: isOver ? 2 : undefined,
              }
            : {
                cursor: canEdit && !busy ? "grab" : "pointer",
                opacity: dragSheet === n ? 0.55 : 1,
                outline: isOver ? "2px dashed #2563eb" : undefined,
                outlineOffset: isOver ? 2 : undefined,
              };
          const tooltip = zName
            ? `${n} · Zone: ${zName} (${zColor})${canEdit ? " · Drag to reorder" : ""}`
            : `${n} · No zone linked${canEdit ? " · Drag to reorder" : ""}`;
          return (
            <button
              key={n}
              role="tab"
              aria-selected={isAct}
              draggable={!!(canEdit && !busy)}
              onDragStart={(e) => {
                setDragSheet(n);
                e.dataTransfer.effectAllowed = "move";
                e.dataTransfer.setData("text/plain", n);
              }}
              onDragOver={(e) => {
                if (!dragSheet || dragSheet === n) return;
                e.preventDefault();
                e.dataTransfer.dropEffect = "move";
                if (dragOverSheet !== n) setDragOverSheet(n);
              }}
              onDragLeave={() => { if (dragOverSheet === n) setDragOverSheet(null); }}
              onDrop={(e) => { e.preventDefault(); handleDropSheet(n); }}
              onDragEnd={() => { setDragSheet(null); setDragOverSheet(null); }}
              className={"btn sm" + (!zColor && isAct ? " primary" : "")}
              style={tabStyle}
              title={tooltip}
              onClick={() => select(n)}
            >
              {n}{dirty.includes(n) ? " •" : ""}
            </button>
          );
        })}
        <button className="btn sm" disabled={!canEdit || busy} onClick={guard(openNewForm)} title="Create worksheet = create RAC">+ Add RAC worksheet</button>
        <button className="btn sm" disabled={!canEdit || busy || !active} onClick={guard(() => setForm({ mode: "rename", name: active || "" }))}>Rename</button>
        <button className="btn sm danger" disabled={!canEdit || busy || !active} onClick={guard(remove)}>Delete…</button>
      </div>
      {form && (
        <form className="card row" style={{ gap: 8, alignItems: "end", flexWrap: "wrap" }} onSubmit={submitForm}>
          <label className="small">Worksheet (RAC) name<br /><input autoFocus required maxLength={31} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
          {form.mode === "new" && (
            <>
              <label className="small">Number of U<br /><input type="number" min="1" max="100" value={form.total_u} onChange={(e) => setForm({ ...form, total_u: e.target.value })} style={{ width: 88 }} /></label>
              <label className="small">
                Zone<br />
                {zones.length > 0 ? (
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                    <select required value={form.zone_id} onChange={(e) => setForm({ ...form, zone_id: e.target.value })} style={{ minWidth: 160 }}>
                      {zones.map((z) => (
                        <option key={z.id} value={z.id}>{z.name}</option>
                      ))}
                    </select>
                    {(() => {
                      const sel = zoneById.get(form.zone_id);
                      return sel ? (
                        <span
                          title={`Zone color: ${sel.fill_color}`}
                          style={{ display: "inline-block", width: 16, height: 16, borderRadius: 4, backgroundColor: sel.fill_color, border: "1px solid rgba(0,0,0,0.2)" }}
                        />
                      ) : null;
                    })()}
                  </span>
                ) : (
                  <span className="badge amber" role="alert">No zones exist in the 3D Digital Twin</span>
                )}
              </label>
            </>
          )}
          <button className="btn primary" disabled={busy || (form.mode === "new" && zones.length === 0)}>{form.mode === "new" ? "Create" : "Rename"}</button>
          <button type="button" className="btn" onClick={() => setForm(null)}>Cancel</button>
          {form.mode === "new" && zones.length === 0 && (
            <span className="small" style={{ color: "var(--red, #b91c1c)", width: "100%" }}>
              No zones are available yet. Please open the 3D Digital Twin and create a zone in the Floor Layout Editor first before adding a RAC worksheet.
            </span>
          )}
          {form.mode === "new" && zones.length > 0 && (
            <span className="small muted">A new worksheet is a new RAC linked to the selected 3D zone. It appears under “Unplaced RACs” in the 3D twin and is never placed automatically.</span>
          )}
        </form>)}
      <div ref={host} data-testid="univer-host" style={{ height: "calc(100vh - 330px)", minHeight: 420, border: "1px solid var(--line, #d0d7de)", borderRadius: 6, overflow: "hidden" }} />
    </div>
  );
}
