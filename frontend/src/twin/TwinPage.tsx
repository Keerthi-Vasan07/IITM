import { Suspense, lazy, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { openRecord } from "../nav.js";
import MachineEditor from "../components/MachineEditor.jsx";
import { onServerEvent } from "../events.js";
import TwinManage, { MachineActions, PowerBadge } from "./TwinManage";
import FloorLayoutEditor from "./FloorLayoutEditor";
import { useTwin } from "./store";
import { focusEntity, goHome, selectMachine, openRack, rearView } from "./actions";
import { fitToView, goOverview, rig, topView, zoomBy } from "./camera";

const Scene = lazy(() => import("./Scene"));
const TYPE_LABEL: any = { MACHINE: "Machine", PERSON: "Person", RAC: "RAC", PDU: "PDU", SOCKET: "Socket", UPS: "UPS", MCB: "MCB", DB: "DB", DEPARTMENT: "Department", POWER: "Power" };

function SearchBox() {
  const [q, setQ] = useState(""), [res, setRes] = useState<any>(null), [open, setOpen] = useState(false), [cur, setCur] = useState(-1), [err, setErr] = useState<string | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const dv = useTwin((s: any) => s.scene?.data_version);
  useEffect(() => {
    if (!q.trim()) { setRes(null); return; }
    let live = true;
    const t = setTimeout(() => api.twinSearch(q).then((r: any) => { if (live) { setRes(r); setCur(-1); setErr(null); } }, (e: any) => live && setErr(e.message)), 160);
    return () => { live = false; clearTimeout(t); };
  }, [q, dv]);
  useEffect(() => {
    const h = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", h); return () => document.removeEventListener("mousedown", h);
  }, []);
  const pick = (r: any) => { setOpen(false); setQ(""); setRes(null); focusEntity(r.id); };
  const key = (e: React.KeyboardEvent) => {
    const n = res?.results?.length || 0;
    if (e.key === "ArrowDown") { e.preventDefault(); setCur((c) => Math.min(n - 1, c + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setCur((c) => Math.max(0, c - 1)); }
    else if (e.key === "Escape") setOpen(false);
    else if (e.key === "Enter" && n) {
      const r = cur >= 0 ? res.results[cur] : (n === 1 || (res.results[0].match.tier <= 1 && res.results[1]?.match.tier > 1)) ? res.results[0] : null;
      if (r) pick(r); else setCur(0);              // several equally good matches: never pick silently
    }
  };
  return (
    <div className="tw-search" ref={box}>
      <input type="search" placeholder="Search person, machine no., hostname, IP, RAC, PDU, socket, UPS, MCB, DB, department…" value={q}
        onChange={(e) => { setQ(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)} onKeyDown={key} aria-label="Search infrastructure" aria-autocomplete="list" role="combobox" aria-expanded={open && !!res} />
      {open && q.trim() && (
        <div className="tw-suggest" role="listbox">
          {err && <div className="tw-empty">{err}</div>}
          {res && res.results.length === 0 && <div className="tw-empty">No match for “{q}”.</div>}
          {res && res.results.map((r: any, i: number) => (
            <div key={r.id} role="option" aria-selected={i === cur} className={"tw-item" + (i === cur ? " cur" : "")} onMouseEnter={() => setCur(i)} onMouseDown={(e) => { e.preventDefault(); pick(r); }}>
              <span className={"tw-type t-" + r.type}>{TYPE_LABEL[r.type] || r.type}</span>
              <span className="tw-main"><b>{r.display}</b>{r.subtitle && <small>{r.subtitle}</small>}
                {r.match?.label && r.match.value && String(r.match.value).toLowerCase() !== String(r.display).toLowerCase() && <small className="tw-matchinfo">Matched {r.match.label}: {r.match.value}</small>}
                {r.person && <small className="tw-related tw-person">
                  {[r.person.department, r.person.email, r.person.mobile_no, r.person.alternate_contact].filter(Boolean).join(" · ")}</small>}
                {r.person && r.person.machines?.length > 0 && <small className="tw-related">
                  {r.person.machines.map((m: any) => `${m.display}${m.rac ? " (" + m.rac.display + (m.positions?.length ? ", " + [].concat(m.positions).join("/") : "") + ")" : ""}`).join(", ")}</small>}
                {!r.person && r.related && (r.related.machines?.length > 0 || r.related.racs?.length > 0) && <small className="tw-related">
                  {r.related.machines?.length > 0 && <>Machines: {r.related.machines.slice(0, 4).map((m: any) => m.display).join(", ")}{r.related.machines.length > 4 ? "…" : ""} </>}
                  {r.related.racs?.length > 0 && <>· RACs: {r.related.racs.map((m: any) => m.display).join(", ")}</>}</small>}</span>
              <span className="tw-meta">{r.type !== "MACHINE" && r.machine_count != null ? `${r.machine_count} machine${r.machine_count === 1 ? "" : "s"}` : ""}{r.match.tier <= 1 ? " · exact" : ""}</span>
            </div>
          ))}
          {res?.truncated && <div className="tw-empty">Showing {res.results.length} of {res.total}. Keep typing to narrow it down.</div>}
        </div>
      )}
    </div>
  );
}

function PowerLine({ p }: { p: any }) {
  const [more, setMore] = useState(false);
  return (
    <div className="small">
      <b>Recorded power rating:</b> {p.value == null ? <span className="null">Not recorded</span> : `${Number(p.value).toLocaleString()} W`}{" "}
      <span className={"badge " + (p.status === "complete" ? "blue" : p.status === "partial" ? "amber" : "grey")}>{p.status === "complete" ? "Verified" : p.status === "partial" ? "Partial" : "Not recorded"}</span>
      <div className="faint">{p.n_included} of {p.n_scope} machines have a recorded rating (rated, not measured).</div>
      {p.excluded.length > 0 && <><button className="link" onClick={() => setMore(!more)}>{more ? "Hide" : "Show"} {p.excluded.length} excluded</button>
        {more && <div className="faint">{p.excluded.map((x: any) => `${x.display} (${x.reason})`).join(", ")}</div>}</>}
    </div>
  );
}

function ResultsPanel() {
  const entity = useTwin((s: any) => s.entity);
  const machineId = useTwin((s: any) => s.machineId);
  if (!entity) return null;
  const e = entity.entity, s = entity.summary;
  const groups: any[] = entity.by_rac.length ? entity.by_rac : [{ rac: null, ids: entity.machines.map((m: any) => m.id) }];
  const byId = new Map(entity.machines.map((m: any) => [m.id, m]));
  return (
    <aside className="tw-results" aria-label="Search results">
      <div className="row between"><span className={"tw-type t-" + e.type}>{TYPE_LABEL[e.type] || e.type}</span>
        <button className="btn ghost sm" onClick={() => useTwin.getState().clearSelection()} aria-label="Close results">✕</button></div>
      <h3 style={{ margin: "6px 0 2px" }}>{e.display}</h3>
      <div className="small muted">{s.machine_count} associated machine{s.machine_count === 1 ? "" : "s"}{s.rac_count != null ? ` in ${s.rac_count} RAC${s.rac_count === 1 ? "" : "s"}` : ""}</div>
      {s.possible_duplicates && <div className="notice small">Other records with a similar name: {s.possible_duplicates.map((x: any) => x.id).join(", ")}. Not merged.</div>}
      {s.capacity && <div className="small" style={{ marginTop: 6 }}><b>Capacity:</b> {s.capacity.used_u} of {s.capacity.total_u} U used, {s.capacity.remaining_u} U free ({s.capacity.utilisation_pct}%)
        {s.capacity.pdus.length > 0 && <div className="faint">PDUs: {s.capacity.pdus.map((p: any) => p.display).join(", ")}</div>}</div>}
      {s.sockets && <div className="small" style={{ marginTop: 6 }}><b>Sockets:</b> {s.sockets.linked ?? "—"} linked{s.sockets.total == null ? "; total not recorded" : ` of ${s.sockets.total}`}</div>}
      <div style={{ marginTop: 6 }}><PowerLine p={s.power} /></div>
      <div className="row" style={{ margin: "8px 0" }}>
        {e.type !== "DEPARTMENT" && <button className="btn sm" onClick={() => openRecord(e.id)}>Open relationships</button>}
        <button className="btn sm" onClick={() => goOverview(1.4)}>Zoom out</button>
      </div>
      <div className="tw-list">
        {entity.machines.length === 0 && <div className="small muted">No machines are associated with this record.</div>}
        {groups.map((g: any, gi: number) => (
          <div key={gi}>
            <div className="tw-group">{g.rac ? <button className="link" onClick={() => openRack(g.rac.id)}>{g.rac.display}</button> : "No RAC recorded"} <span className="faint">· {g.ids.length} machine{g.ids.length === 1 ? "" : "s"}</span></div>
            {g.ids.map((id: string) => { const m: any = byId.get(id); return (
              <button key={id} className={"tw-mrow" + (machineId === id ? " on" : "")} onClick={() => selectMachine(id, { keepEntity: true })}>
                <b>{m.display}</b><span>{m.rac ? m.rac.display : "no RAC"}{m.u_range ? ` · ${m.u_range}` : " · no position"}</span>
                <small>{m.owners.map((o: any) => o.display).join(", ") || "no owner recorded"}{m.hostname ? ` · ${m.hostname}` : ""}</small>
              </button>); })}
          </div>
        ))}
      </div>
      <div className="small faint" style={{ marginTop: 6 }}>Select a machine: the camera travels to its RAC, then to the machine, and opens its details.</div>
    </aside>
  );
}

function Toolbar() {
  const st = useTwin();
  const { mode, carry, showCables, inspectRack, scene, saveState, saveError } = st;
  const unplaced = (scene?.racks || []).filter((r: any) => !r.layout.placed);
  const savePos = async (patch: any) => {
    st.setSaveState("saving");
    try {
      await api.saveRacPlacement(carry.id, {
        position_x: patch.x ?? 0,
        position_z: patch.z ?? 0,
        rotation_y: patch.rotation ?? 0,
        is_placed: !!patch.placed,
        auto_snap: false,
      });
      useTwin.setState({ carry: null });
      await st.load();
      st.setSaveState("saved");
      st.say("Layout saved");
    } catch (e: any) {
      st.setSaveState("failed", e.message || "Save failed");
      st.say(e.message, true);
    }
  };
  return (
    <div className="tw-toolbar">
      <button className="btn sm primary" onClick={() => fitToView()} title="Fit the entire floor in the viewport">Fit to view</button>
      <button className="btn sm" onClick={() => topView()} title="Top-down view of the floor">Top</button>
      <button className="btn sm" onClick={() => goOverview()} title="Isometric view of the floor">Isometric</button>
      <button className="btn sm" onClick={() => goHome()} title="Reset camera and clear selection">Reset view</button>
      {saveState !== "idle" && (
        <span
          className={"badge " + (saveState === "saved" ? "blue" : saveState === "failed" ? "amber" : "grey")}
          role="status"
          title={saveError || undefined}
        >
          {saveState === "saving" ? "Saving..." : saveState === "saved" ? "Saved" : "Save failed"}
        </span>
      )}
      <button className={"btn sm" + (showCables ? " on" : "")} aria-pressed={showCables} onClick={() => useTwin.setState({ showCables: !showCables })}>Cables {showCables ? "on" : "off"}</button>
      <button className={"btn sm" + (st.zoneEditor ? " on" : "")} aria-pressed={!!st.zoneEditor} onClick={() => useTwin.setState({ zoneEditor: !st.zoneEditor, manage: false })}>
        Floor Layout Editor{scene?.zones?.length ? ` (${scene.zones.length})` : ""}
      </button>
      <button className={"btn sm" + (st.manage ? " on" : "")} aria-pressed={!!st.manage} onClick={() => useTwin.setState({ manage: !st.manage, zoneEditor: false })}>
        Manage{unplaced.length ? ` (${unplaced.length} unplaced)` : ""}</button>
      <button className="btn sm" onClick={() => document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen()}>Fullscreen</button>
      <span className="tw-sep" />
      <button className={"btn sm" + (mode === "build" ? " on" : "")} aria-pressed={mode === "build"} onClick={() => useTwin.setState({ mode: mode === "build" ? "explore" : "build", carry: null })}>
        {mode === "build" ? "Layout mode: on" : "Edit floor layout"}
      </button>
      {mode === "build" && carry && <>
        <button className="btn sm" onClick={() => useTwin.setState({ carry: { ...carry, rotation: (carry.rotation + 90) % 360 } })}>Rotate (R)</button>
        <button className="btn sm" onClick={() => savePos({ x: 0, z: 0, rotation: 0, placed: false })}>Remove from floor</button>
        <button className="btn sm" onClick={() => useTwin.setState({ carry: null })}>Cancel</button></>}
      {mode === "build" && !carry && unplaced.map((r: any) => <button key={r.id} className="btn sm" onClick={() => { useTwin.setState({ carry: { id: r.id, rotation: 0 } }); topView(); }}>Place {r.name}</button>)}
      {inspectRack && mode === "explore" && <>
        <button className="btn sm" onClick={() => rearView()}>Rear view (PDUs)</button>
        <button className="btn sm" onClick={() => useTwin.setState({ inspectRack: null })}>Close rack door</button></>}
    </div>
  );
}

export default function TwinPage({ active, focus }: { active: boolean; focus: { entity: string; ts: number } | null }) {
  const scene = useTwin((s: any) => s.scene);
  const loading = useTwin((s: any) => s.loading);
  const error = useTwin((s: any) => s.error);
  const machineId = useTwin((s: any) => s.machineId);
  const toast = useTwin((s: any) => s.toast);
  const mode = useTwin((s: any) => s.mode);
  const navMode = useTwin((s: any) => s.navMode);
  const selectedZoneId = useTwin((s: any) => s.selectedZoneId);
  const zoneEditor = useTwin((s: any) => s.zoneEditor);
  const first = useRef(true);

  useEffect(() => onServerEvent((ev: any) => {      // workbook / layout changed elsewhere (Excel, browser editor, another user): refresh in place
    if (ev.kind === "data_changed" || ev.kind === "layout_changed") useTwin.getState().refresh();
  }), []);
  useEffect(() => { useTwin.getState().load(); (window as any).__iitmTwin = { store: useTwin, rig }; }, []);   // handle for browser tests
  useEffect(() => { if (scene && first.current) { first.current = false; setTimeout(() => goOverview(0.01), 60); } }, [scene]);
  useEffect(() => { if (scene && active && focus) { const t = setTimeout(() => focusEntity(focus.entity), 120); return () => clearTimeout(t); } }, [focus?.ts, !!scene, active]); // eslint-disable-line
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.tagName === "INPUT" || (e.target as HTMLElement)?.tagName === "SELECT") return;
      const s = useTwin.getState();
      if (e.key === "r" && s.carry) useTwin.setState({ carry: { ...s.carry, rotation: (s.carry.rotation + 90) % 360 } });
      if (e.key === "Escape") { if (s.carry) useTwin.setState({ carry: null }); else if (s.machineId || s.entity) s.clearSelection(); }
    };
    window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k);
  }, []);

  const unmapped = scene?.mapping?.unmapped_entities || [];
  return (
    <div className={"tw" + (machineId ? " with-panel" : "")}>
      <div className="tw-stage">
        <Suspense fallback={<div className="tw-loading">Loading 3D engine…</div>}><Scene active={active} /></Suspense>
        <div className="tw-top"><SearchBox /><Toolbar /></div>
        <ResultsPanel />
        {useTwin((s: any) => s.manage) && <TwinManage onClose={() => useTwin.setState({ manage: false })} />}
        {useTwin((s: any) => s.zoneEditor) && <FloorLayoutEditor onClose={() => { useTwin.setState({ zoneEditor: false }); useTwin.getState().load(); }} />}
        {(() => {
          const z = selectedZoneId && !zoneEditor && scene?.zones?.find((x: any) => x.id === selectedZoneId);
          if (!z) return null;
          return (
            <div className="card" style={{ position: "absolute", right: 16, bottom: 48, zIndex: 20, width: 250, padding: 10, boxShadow: "0 4px 16px rgba(0,0,0,0.12)" }}>
              <div className="row between" style={{ marginBottom: 4 }}>
                <b>{z.name}</b>
                <button className="btn ghost sm" onClick={() => useTwin.setState({ selectedZoneId: null })} aria-label="Close zone info">✕</button>
              </div>
              <div className="small muted">
                <div><b>ID:</b> {z.id}</div>
                <div><b>Area:</b> {z.metrics?.area_sqft?.toLocaleString() ?? 0} sq ft</div>
                <div><b>Bounds:</b> {z.metrics?.width_ft ?? 0} × {z.metrics?.length_ft ?? 0} ft</div>
                <div><b>Tiles ({z.tile_w_ft}×{z.tile_l_ft} ft):</b> {z.metrics?.total_tiles ?? 0} ({z.metrics?.full_tiles ?? 0} full, {z.metrics?.partial_tiles ?? 0} partial)</div>
              </div>
              <div className="row between small" style={{ marginTop: 6 }}>
                <label>
                  <input type="checkbox" checked={z.grid_visible !== false} onChange={async (e) => {
                    await api.updateZone(z.id, { grid_visible: e.target.checked });
                    useTwin.getState().load();
                  }} /> Show zone grid
                </label>
              </div>
            </div>
          );
        })()}
        {loading && <div className="tw-loading">Loading infrastructure…</div>}
        {error && <div className="tw-loading"><div className="notice">Could not load the 3D scene: {error}<div><button className="btn sm" onClick={() => useTwin.getState().load()}>Retry</button></div></div></div>}
        {mode === "build" && <div className="tw-hint">{useTwin.getState().carry ? "Click the floor to drop the rack · R rotates · Esc cancels" : "Click a rack to pick it up. Floor positions are layout settings, not inventory data."}</div>}
        {scene && !zoneEditor && (
          <div className="tw-cam-hud" aria-label="Camera navigation controls">
            <button className="btn sm" onClick={() => zoomBy(0.75)} title="Zoom in" aria-label="Zoom in">+</button>
            <button className="btn sm" onClick={() => zoomBy(1.35)} title="Zoom out" aria-label="Zoom out">−</button>
            <span className="tw-sep" />
            <button
              className={"btn sm" + (navMode === "pan" ? " on" : "")}
              aria-pressed={navMode === "pan"}
              onClick={() => useTwin.setState({ navMode: navMode === "pan" ? "orbit" : "pan" })}
              title={navMode === "pan" ? "Pan mode active (left-drag pans, right-drag rotates)" : "Orbit mode active (left-drag rotates, right-drag pans)"}
            >
              {navMode === "pan" ? "Pan" : "Orbit"}
            </button>
            <button className="btn sm" onClick={() => fitToView()} title="Fit entire floor to view">Fit</button>
            <button className="btn sm" onClick={() => goHome()} title="Reset camera to default view">Reset</button>
          </div>
        )}
        {scene && (
          <div className="tw-legend" aria-label="Legend">
            <span><i style={{ background: "#2f6fed" }} /> PDU in column 1</span><span><i style={{ background: "#e8890c" }} /> PDU in column 2</span>
            {unmapped.length > 0 && <span title={unmapped.map((u: any) => `${u.display}: ${u.reason}`).join("\n")}>{unmapped.length} record(s) not drawn</span>}
            {scene.issues.length > 0 && <span title={scene.issues.map((u: any) => u.message).join("\n")}>{scene.issues.length} data note(s)</span>}
          </div>
        )}
        {toast && <div className={"tw-toast" + (toast.err ? " err" : "")} role="status">{toast.t}</div>}
      </div>
      {machineId && (
        <aside className="tw-dock" aria-label="Machine information">
          <div style={{ padding: "0 12px" }}><PowerBadge machine={useTwin.getState().machineById(machineId)} /><MachineActions machine={useTwin.getState().machineById(machineId)} /></div>
          <MachineEditor key={machineId} machineId={machineId} onClose={() => useTwin.setState({ machineId: null })}
            onSaved={() => { useTwin.getState().refresh(); useTwin.getState().say("Saved. 3D scene and search refreshed."); }} />
        </aside>
      )}
    </div>
  );
}
