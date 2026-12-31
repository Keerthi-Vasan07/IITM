import { useEffect, useState } from "react";
import { api, getEditToken } from "../api.js";
import { useTwin } from "./store";
import { openRack } from "./actions";
import { topView } from "./camera";

const say = (t: string, err = false) => useTwin.getState().say(t, err);
const msgOf = (e: any) => {
  const iss = e?.payload?.issues;
  return iss && iss.length ? iss.map((i: any) => i.message).join(" ") : e.message || String(e);
};

/** Power summary for the selected machine: mode, which PDUs, and whether the two feeds are really independent. */
export function PowerBadge({ machine }: { machine: any }) {
  const p = machine?.power;
  if (!p) return null;
  const mode = p.mode === "dual" ? "Dual-source" : p.mode === "single" ? "Single-source" : p.mode === "multi" ? "Multi-source" : "No power connection recorded";
  const r = p.redundancy || {};
  const label = r.status === "independent" ? "Independent feeds" : r.status === "shared_upstream" ? "Feeds share upstream equipment" : r.status === "unknown" ? "Upstream path not recorded" : null;
  return (
    <div className="card small" aria-label="Power connections" style={{ marginTop: 8 }}>
      <div><b>{mode}</b> {label && <span className={"badge " + (r.status === "independent" ? "blue" : "amber")}>{label}</span>}</div>
      {p.pdu_names?.length > 0 && <div>Connected to {p.pdu_names.join(" and ")}</div>}
      {r.note && <div className="faint">{r.note}</div>}
      {p.upstream && Object.entries(p.upstream).map(([pdu, u]: any) => (
        <div key={pdu} className="faint">{(p.pdu_names || [])[p.pdu_ids.indexOf(pdu)] || pdu}: {["ups", "db", "mcb", "socket"].filter((k) => u[k]?.length).map((k) => `${k.toUpperCase()} ${u[k].join(", ")}`).join(" · ") || "no upstream recorded"}</div>))}
    </div>
  );
}

/** Move or delete the selected machine (writes to the workbook; ID stays the same). */
export function MachineActions({ machine }: { machine: any }) {
  const racks = useTwin((s: any) => s.scene?.racks || []);
  const [rac, setRac] = useState(machine?.rac_id || ""), [u, setU] = useState(1), [busy, setBusy] = useState(false), [open, setOpen] = useState(false);
  useEffect(() => { setRac(machine?.rac_id || ""); }, [machine?.id]);
  if (!machine) return null;
  const done = async (ok: string, clear = false) => { say(ok); if (clear) useTwin.getState().clearSelection(); await useTwin.getState().refresh(); };
  const move = async () => { setBusy(true); try { await api.moveMachine(machine.id, { rac_id: rac, u_bottom: Number(u) }); await done(`${machine.number} moved. Workbook updated.`); setOpen(false); } catch (e: any) { say(msgOf(e), true); } finally { setBusy(false); } };
  const del = async () => {
    if (!window.confirm(`Delete machine ${machine.number}?\n\nIts rows are cleared in the workbook (a backup is taken first and the change is recorded in the activity log).`)) return;
    setBusy(true); try { await api.deleteMachine(machine.id); await done(`${machine.number} deleted from the workbook.`, true); } catch (e: any) { say(msgOf(e), true); } finally { setBusy(false); }
  };
  return (
    <div className="row" style={{ gap: 6, flexWrap: "wrap", margin: "8px 0" }}>
      <button className="btn sm" onClick={() => setOpen(!open)} aria-expanded={open}>Move…</button>
      <button className="btn sm danger" disabled={busy} onClick={del}>Delete machine…</button>
      {open && <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
        <select value={rac} onChange={(e) => setRac(e.target.value)} aria-label="Move to RAC">{racks.map((r: any) => <option key={r.id} value={r.id}>{r.name}</option>)}</select>
        <label className="small">Bottom U <input type="number" min={1} value={u} onChange={(e) => setU(Number(e.target.value))} style={{ width: 60 }} aria-label="New bottom U" /></label>
        <button className="btn sm primary" disabled={busy} onClick={move}>Move</button></div>}
    </div>
  );
}

function AddRac({ onDone }: { onDone: () => void }) {
  const [name, setName] = useState(""), [u, setU] = useState(42), [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true);
    try { const r: any = await api.createRac({ name: name.trim(), total_u: Number(u) }); say(`Created ${name.trim()} (worksheet added to the workbook). Place it on the floor from Unplaced RACs.`); setName(""); onDone(); void r; }
    catch (e2: any) { say(msgOf(e2), true); } finally { setBusy(false); }
  };
  return (
    <form onSubmit={submit} className="stack" style={{ gap: 6 }}>
      <b>Add RAC</b>
      <div className="small faint">Creates a new worksheet in the workbook. It is not placed in the arena until you place it.</div>
      <input required placeholder="RAC / worksheet name" value={name} maxLength={31} onChange={(e) => setName(e.target.value)} aria-label="New RAC name" />
      <label className="small">Total U <input type="number" min={1} max={100} value={u} onChange={(e) => setU(Number(e.target.value))} style={{ width: 70 }} aria-label="Total U" /></label>
      <button className="btn sm primary" disabled={busy || !name.trim()}>Create RAC</button>
    </form>
  );
}

function RackTools({ rack, onDone }: { rack: any; onDone: () => void }) {
  const [name, setName] = useState(rack.name), [u, setU] = useState(rack.total_u);
  const [m, setM] = useState<any>({ machine_number: "", machine_name: "", hostname: "", ip_address: "", machine_model: "", os: "" });
  const [uBottom, setUBottom] = useState(1), [uSize, setUSize] = useState(1), [pdu1, setPdu1] = useState(""), [pdu2, setPdu2] = useState("");
  const [busy, setBusy] = useState(false);
  const scene = useTwin((s: any) => s.scene);
  const pdus = (scene?.pdus || []).filter((p: any) => p.rac_id === rack.id);
  useEffect(() => { setName(rack.name); setU(rack.total_u); }, [rack.id, rack.name, rack.total_u]);
  const run = async (fn: () => Promise<any>, ok: string) => {
    setBusy(true);
    try { await fn(); say(ok); onDone(); } catch (e: any) { say(msgOf(e), true); } finally { setBusy(false); }
  };
  return (
    <div className="stack" style={{ gap: 8 }}>
      <b>{rack.name}</b>
      <div className="small faint">{rack.used_u} of {rack.total_u} U used · {rack.remaining_u} U free · worksheet “{rack.sheet}”</div>
      <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
        <input value={name} onChange={(e) => setName(e.target.value)} aria-label="RAC name" maxLength={31} style={{ width: 120 }} />
        <input type="number" value={u} onChange={(e) => setU(Number(e.target.value))} aria-label="RAC total U" style={{ width: 60 }} />
        <button className="btn sm" disabled={busy} onClick={() => run(() => api.updateRac(rack.id, { name: name.trim(), total_u: Number(u) }), "RAC updated in the workbook.")}>Rename / resize</button>
      </div>
      <button className="btn sm danger" disabled={busy} onClick={() => window.confirm(`Archive ${rack.name}?\n\nThe worksheet and its machines are saved to storage/archive (restorable) and removed from the workbook.`) &&
        run(() => api.deleteRac(rack.id), `${rack.name} archived.`)}>Delete (archive) RAC…</button>
      <hr />
      <b>Add machine to {rack.name}</b>
      <form className="stack" style={{ gap: 4 }} onSubmit={(e) => { e.preventDefault();
        run(() => api.createMachine({ rac_id: rack.id, machine: Object.fromEntries(Object.entries(m).filter(([, v]) => v)), u_bottom: Number(uBottom), u_size: Number(uSize), power: { pdu_1: pdu1 || undefined, pdu_2: pdu2 || undefined } }),
          `Machine ${m.machine_number} added to the workbook.`).then(() => setM({ machine_number: "", machine_name: "", hostname: "", ip_address: "", machine_model: "", os: "" })); }}>
        {[["machine_number", "Machine number *"], ["machine_name", "Name"], ["hostname", "Hostname"], ["ip_address", "IP address"], ["machine_model", "Model"], ["os", "OS"]].map(([k, l]) =>
          <input key={k} required={k === "machine_number"} placeholder={l} aria-label={l} value={m[k]} onChange={(e) => setM({ ...m, [k]: e.target.value })} />)}
        <div className="row" style={{ gap: 6 }}>
          <label className="small">Bottom U <input type="number" min={1} max={rack.total_u} value={uBottom} onChange={(e) => setUBottom(Number(e.target.value))} style={{ width: 60 }} aria-label="Bottom U" /></label>
          <label className="small">Size (U) <input type="number" min={1} max={rack.total_u} value={uSize} onChange={(e) => setUSize(Number(e.target.value))} style={{ width: 60 }} aria-label="Size in U" /></label>
        </div>
        <div className="row" style={{ gap: 6 }}>
          <select value={pdu1} onChange={(e) => setPdu1(e.target.value)} aria-label="PDU 1"><option value="">PDU 1 (optional)</option>{pdus.map((p: any) => <option key={p.id} value={p.name}>{p.name}</option>)}</select>
          <select value={pdu2} onChange={(e) => setPdu2(e.target.value)} aria-label="PDU 2"><option value="">PDU 2 (dual-source)</option>{pdus.map((p: any) => <option key={p.id} value={p.name}>{p.name}</option>)}</select>
        </div>
        <button className="btn sm primary" disabled={busy || !m.machine_number}>Add machine</button>
      </form>
    </div>
  );
}

function FloorSettings({ onDone }: { onDone: () => void }) {
  const scene = useTwin((s: any) => s.scene);
  const f = scene?.floor;
  const [d, setD] = useState<any>(f);
  const [lim, setLim] = useState<any>(null);
  useEffect(() => { setD(f); }, [f?.width, f?.length, f?.grid_spacing, f?.grid_visible, f?.floor_color, f?.grid_color, f?.wall_visible]);
  useEffect(() => { api.floor().then((r: any) => setLim(r.limits)).catch(() => undefined); }, []);
  if (!d) return null;
  const set = (k: string, v: any) => setD({ ...d, [k]: v });
  const save = async (patch: any = {}) => {
    try { await api.saveFloor({ ...d, ...patch }); say("Floor saved. No rack was moved."); onDone(); } catch (e: any) { say(msgOf(e), true); }
  };
  const step = (k: "width" | "length", delta: number) => save({ [k]: Math.round((Number(d[k]) + delta) * 100) / 100 });
  return (
    <div className="stack" style={{ gap: 6 }}>
      <b>Floor</b>
      {(["width", "length"] as const).map((k) => (
        <div key={k} className="row" style={{ gap: 4, alignItems: "center" }}>
          <span className="small" style={{ width: 52 }}>{k === "width" ? "Width" : "Length"} (m)</span>
          <button className="btn sm" aria-label={`Decrease ${k}`} onClick={() => step(k, -1)}>−</button>
          <input type="number" step="0.1" value={d[k]} onChange={(e) => set(k, e.target.value === "" ? "" : Number(e.target.value))} style={{ width: 70 }} aria-label={`Floor ${k}`} />
          <button className="btn sm" aria-label={`Increase ${k}`} onClick={() => step(k, 1)}>+</button>
        </div>))}
      {lim && <div className="small faint">Allowed {lim.width?.[0]}–{lim.width?.[1]} m. Shrinking is refused if a rack would end up outside.</div>}
      <label className="small"><input type="checkbox" checked={!!d.grid_visible} onChange={(e) => set("grid_visible", e.target.checked)} /> Show grid</label>
      <label className="small">Grid spacing (m) <input type="number" step="0.05" min="0.1" value={d.grid_spacing} onChange={(e) => set("grid_spacing", Number(e.target.value))} style={{ width: 70 }} aria-label="Grid spacing" /></label>
      <label className="small">Floor colour <input type="color" value={d.floor_color} onChange={(e) => set("floor_color", e.target.value)} aria-label="Floor colour" /></label>
      <label className="small">Grid colour <input type="color" value={d.grid_color} onChange={(e) => set("grid_color", e.target.value)} aria-label="Grid colour" /></label>
      <label className="small"><input type="checkbox" checked={d.wall_visible !== false} onChange={(e) => set("wall_visible", e.target.checked)} /> Show floor edge</label>
      <button className="btn sm primary" onClick={() => save()}>Save floor</button>
    </div>
  );
}

function ExportPanel() {
  const racks = useTwin((s: any) => s.scene?.racks || []);
  const inspect = useTwin((s: any) => s.inspectRack);
  const [fmt, setFmt] = useState("obj"), [scope, setScope] = useState("arena"), [rac, setRac] = useState(""), [sel, setSel] = useState<string[]>([]), [unit, setUnit] = useState(""), [scale, setScale] = useState(1);
  const [cables, setCables] = useState(true), [split, setSplit] = useState(false), [busy, setBusy] = useState(false), [report, setReport] = useState<any>(null);
  useEffect(() => { if (inspect) setRac(inspect); }, [inspect]);
  const go = async () => {
    setBusy(true); setReport(null);
    const p = new URLSearchParams({ format: fmt, scope, scale: String(scale) });
    if (unit) p.set("unit", unit);
    if (scope === "rac") p.set("racs", rac);
    if (scope === "selection") p.set("racs", sel.join(","));
    if (fmt === "obj") p.set("cables", cables ? "1" : "0");
    if (fmt === "stl" && split) p.set("split", "1");
    try {
      const headers: any = {}; const et = getEditToken();
      if (et) headers["X-Edit-Token"] = et;
      const res = await fetch("/api/twin/export?" + p.toString(), { headers });
      if (!res.ok) { let m = `HTTP ${res.status}`; try { m = (await res.json()).message || m; } catch { /* not JSON */ } throw new Error(m); }
      const blob = await res.blob();
      const cd = res.headers.get("Content-Disposition") || "";
      const name = (/filename\*?=(?:UTF-8'')?"?([^";]+)/i.exec(cd) || [])[1] || `arena.${fmt === "obj" ? "zip" : "stl"}`;
      const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = decodeURIComponent(name); document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 4000);
      let rep: any = {}, warn: string[] = [];
      try { rep = JSON.parse(res.headers.get("X-Export-Report") || "{}"); warn = JSON.parse(res.headers.get("X-Export-Warnings") || "[]"); } catch { /* optional headers */ }
      setReport({ rep, warn, name: decodeURIComponent(name), size: blob.size });
      say(`Downloaded ${decodeURIComponent(name)} (${Math.round(blob.size / 1024)} KB)`);
    } catch (e: any) { say(msgOf(e), true); } finally { setBusy(false); }
  };
  return (
    <div className="stack" style={{ gap: 6 }}>
      <b>Download 3D model</b>
      <label className="small">Format <select value={fmt} onChange={(e) => setFmt(e.target.value)} aria-label="Export format">
        <option value="obj">OBJ + MTL + texture (ZIP)</option><option value="stl">STL (3D printing)</option></select></label>
      <label className="small">Scope <select value={scope} onChange={(e) => setScope(e.target.value)} aria-label="Export scope">
        <option value="arena">Complete arena</option><option value="rac">One RAC with its machines</option><option value="selection">Selected RACs</option></select></label>
      {scope === "selection" && <div className="small">{racks.map((r: any) => <label key={r.id} style={{ display: "block" }}><input type="checkbox" checked={sel.includes(r.id)}
        onChange={(e) => setSel(e.target.checked ? [...sel, r.id] : sel.filter((x) => x !== r.id))} /> {r.name}</label>)}</div>}
      {scope === "rac" && <select value={rac} onChange={(e) => setRac(e.target.value)} aria-label="RAC to export"><option value="">Choose RAC…</option>
        {racks.map((r: any) => <option key={r.id} value={r.id}>{r.name}</option>)}</select>}
      <label className="small">Units <select value={unit} onChange={(e) => setUnit(e.target.value)} aria-label="Export unit"><option value="">Default ({fmt === "stl" ? "mm" : "m"})</option>
        <option value="m">m</option><option value="cm">cm</option><option value="mm">mm</option><option value="in">inch</option></select></label>
      <label className="small">Scale <input type="number" min="0.001" step="0.01" value={scale} onChange={(e) => setScale(Number(e.target.value))} style={{ width: 80 }} aria-label="Export scale" /> <span className="faint">(0.1 = 1:10)</span></label>
      {fmt === "obj" && <label className="small"><input type="checkbox" checked={cables} onChange={(e) => setCables(e.target.checked)} /> Include cables</label>}
      {fmt === "stl" && <label className="small"><input type="checkbox" checked={split} onChange={(e) => setSplit(e.target.checked)} /> One STL per RAC (ZIP)</label>}
      <button className="btn sm primary" disabled={busy || (scope === "rac" && !rac) || (scope === "selection" && !sel.length)} onClick={go}>{busy ? "Preparing…" : "Download"}</button>
      {report && <div className="small">
        <div>{report.name} · {Math.round(report.size / 1024)} KB{report.rep.triangles ? ` · ${report.rep.triangles} triangles` : ""}{report.rep.watertight != null ? ` · ${report.rep.watertight ? "watertight" : "not watertight"}` : ""}</div>
        {report.warn.map((w: string, i: number) => <div key={i} className="notice small">{w}</div>)}</div>}
    </div>
  );
}

export default function TwinManage({ onClose }: { onClose: () => void }) {
  const scene = useTwin((s: any) => s.scene);
  const inspect = useTwin((s: any) => s.inspectRack);
  const [tab, setTab] = useState<"racs" | "floor" | "export">("racs");
  const [can, setCan] = useState(true);
  const refresh = () => useTwin.getState().refresh();
  useEffect(() => { api.health().then((h: any) => setCan(!!(h.editing && h.editing.authorised))).catch(() => undefined); }, []);
  const unplaced = (scene?.racks || []).filter((r: any) => !r.layout.placed);
  const rack = (scene?.racks || []).find((r: any) => r.id === inspect);
  const place = (id: string) => { useTwin.setState({ mode: "build", carry: { id, rotation: 0 } }); topView(); say("Click the floor to drop the rack. R rotates, Esc cancels."); };
  return (
    <aside className="tw-manage card" aria-label="Manage infrastructure" style={{ position: "absolute", left: 12, top: 64, width: 300, maxHeight: "calc(100% - 90px)", overflow: "auto", zIndex: 5 }}>
      <div className="row between"><b>Manage</b><button className="btn ghost sm" onClick={onClose} aria-label="Close manage panel">✕</button></div>
      <div className="row" style={{ gap: 4, margin: "6px 0" }} role="tablist">
        {([["racs", "RACs"], ["floor", "Floor"], ["export", "3D export"]] as const).map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} className={"btn sm" + (tab === k ? " primary" : "")} onClick={() => setTab(k)}>{l}</button>)}
      </div>
      {!can && tab !== "export" && <div className="notice small">Editing is off. Enter the edit token in Settings to change the infrastructure.</div>}
      {tab === "racs" && (
        <div className="stack" style={{ gap: 12 }}>
          <div className="stack" style={{ gap: 4 }} data-testid="unplaced-racs">
            <b>Unplaced RACs ({unplaced.length})</b>
            {unplaced.length === 0 && <div className="small faint">Every RAC has a position. A new worksheet appears here until you place it.</div>}
            {unplaced.map((r: any) => (
              <div
                key={r.id}
                draggable={can}
                onDragStart={(e) => {
                  e.dataTransfer.setData("application/x-iitm-rac", r.id);
                  e.dataTransfer.setData("text/plain", r.id);
                  e.dataTransfer.effectAllowed = "move";
                  useTwin.setState({ mode: "build", carry: { id: r.id, rotation: 0 } });
                }}
                onDragEnd={() => {
                  // Only clear carry if drop did not happen (placed successfully already cleared it)
                  if (useTwin.getState().carry?.id === r.id) {
                    useTwin.setState({ carry: null, cursor: null });
                  }
                }}
                title={can ? `Drag ${r.name} onto the 3D floor/zone, or click Place` : undefined}
                className="row between"
                style={{
                  alignItems: "center",
                  padding: "4px 6px",
                  borderRadius: 6,
                  border: "1px dashed #cbd5e1",
                  background: "#f8fafc",
                  cursor: can ? "grab" : "default",
                }}
              >
                <span style={{ display: "grid", gap: 1 }}>
                  <span><b>{r.name}</b> <span className="small faint">{r.total_u} U · {r.machine_ids?.length ?? 0} machine(s)</span></span>
                  {r.zone_name && (
                    <span className="small faint" title="Provisional workbook zone; confirmed or overridden when placed in 3D">
                      Provisional: <span style={{ display: "inline-block", width: 8, height: 8, borderRadius: 2, backgroundColor: r.zone_color || "#64748b", marginRight: 3, verticalAlign: "middle" }} />{r.zone_name}
                    </span>
                  )}
                </span>
                <button className="btn sm primary" onClick={() => place(r.id)} aria-label={`Place ${r.name} in the arena`}>Place</button>
              </div>))}
          </div>
          <fieldset disabled={!can} style={{ border: 0, padding: 0, margin: 0 }}>
            <AddRac onDone={refresh} />
            <hr />
            {rack ? <RackTools rack={rack} onDone={refresh} /> : <div className="small faint">Open a RAC (click it) to rename, resize, delete it or add machines.
              {(scene?.racks || []).length > 0 && <div style={{ marginTop: 4 }}>{(scene.racks as any[]).map((r) => <button key={r.id} className="link" style={{ marginRight: 8 }} onClick={() => openRack(r.id)}>{r.name}</button>)}</div>}</div>}
          </fieldset>
        </div>)}
      {tab === "floor" && <fieldset disabled={!can} style={{ border: 0, padding: 0, margin: 0 }}><FloorSettings onDone={refresh} /></fieldset>}
      {tab === "export" && <ExportPanel />}
    </aside>
  );
}
