import { useEffect, useState } from "react";
import { api } from "../api.js";
import { useTwin } from "./store";
import { topView } from "./camera";

const FEET_TO_M = 0.6096;

export default function FloorEditor({ onClose }: { onClose: () => void }) {
  const scene = useTwin((s: any) => s.scene);
  const drawing = useTwin((s: any) => s.drawing);
  const drawPoints: [number, number][] = useTwin((s: any) => s.drawPoints);
  const selectedZoneId: string | null = useTwin((s: any) => s.selectedZoneId);
  const say = useTwin((s: any) => s.say);
  const load = useTwin((s: any) => s.load);

  const zones: any[] = scene?.zones || [];
  const racks: any[] = scene?.racks || [];
  const selected = zones.find((z) => z.id === selectedZoneId) || null;

  const [newName, setNewName] = useState("");
  const [form, setForm] = useState<any>({});
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (selected) {
      setForm({
        name: selected.name,
        width_ft: selected.metrics?.width_ft ?? 10,
        length_ft: selected.metrics?.length_ft ?? 10,
        tile_w_ft: selected.tile_w_ft ?? 1,
        tile_l_ft: selected.tile_l_ft ?? 1,
        grid_visible: selected.grid_visible !== false,
        grid_color: selected.grid_color || "#2f6fed",
        fill_color: selected.fill_color || "#2f6fed",
        wall_visible: selected.wall_visible !== false,
        wall_height: selected.wall_height ?? 0.9,
        wall_thickness: selected.wall_thickness ?? 0.08,
        wall_color: selected.wall_color || "#64748b",
      });
    }
  }, [selected?.id, selected?.updated_at]); // eslint-disable-line

  const startDraw = () => {
    useTwin.setState({ drawing: true, drawPoints: [], selectedZoneId: null, carry: null, mode: "explore" });
    topView();
    say("Click on the 3D floor to add boundary points (3+ points), then click Finish Drawing.");
  };

  const cancelDraw = () => {
    useTwin.setState({ drawing: false, drawPoints: [] });
  };

  const finishDraw = async () => {
    if (drawPoints.length < 3) {
      say("Click at least 3 points on the floor to close a zone boundary.", true);
      return;
    }
    setBusy(true);
    try {
      const res = await api.createZone({
        name: newName.trim() || undefined,
        points: drawPoints,
        tile_w_ft: 1,
        tile_l_ft: 1,
      });
      setNewName("");
      useTwin.setState({ drawing: false, drawPoints: [], selectedZoneId: res.zone.id });
      await load();
      say(`Created "${res.zone.name}" (${res.zone.metrics.area_sqft} sq ft · ${res.zone.metrics.total_tiles} tiles)`);
    } catch (e: any) {
      say(e.message, true);
    } finally {
      setBusy(false);
    }
  };

  const saveZone = async (patch?: any) => {
    if (!selected) return;
    setBusy(true);
    try {
      const body = patch || {
        name: form.name,
        width_ft: Number(form.width_ft),
        length_ft: Number(form.length_ft),
        tile_w_ft: Number(form.tile_w_ft),
        tile_l_ft: Number(form.tile_l_ft),
        grid_visible: !!form.grid_visible,
        grid_color: form.grid_color,
        fill_color: form.fill_color,
        wall_visible: !!form.wall_visible,
        wall_height: Number(form.wall_height),
        wall_thickness: Number(form.wall_thickness),
        wall_color: form.wall_color,
      };
      const res = await api.updateZone(selected.id, body);
      await load();
      say(`Saved "${res.zone.name}" (${res.zone.metrics.total_tiles} tiles)`);
    } catch (e: any) {
      say(e.message, true);
    } finally {
      setBusy(false);
    }
  };

  const deleteZone = async () => {
    if (!selected) return;
    if (!window.confirm(`Delete zone "${selected.name}"?\n\nYour RACs, machines, persons and power connections will NOT be deleted.`)) return;
    setBusy(true);
    try {
      await api.deleteZone(selected.id);
      useTwin.setState({ selectedZoneId: null });
      await load();
      say(`Deleted zone "${selected.name}". All infrastructure preserved.`);
    } catch (e: any) {
      say(e.message, true);
    } finally {
      setBusy(false);
    }
  };

  const toggleRac = async (racId: string, assigned: boolean) => {
    if (!selected) return;
    try {
      await api.assignRacToZone(selected.id, racId, assigned);
      await load();
    } catch (e: any) {
      say(e.message, true);
    }
  };

  const setTilePreset = (size: number) => {
    setForm((f: any) => ({ ...f, tile_w_ft: size, tile_l_ft: size }));
    saveZone({ tile_w_ft: size, tile_l_ft: size });
  };

  const m = selected?.metrics;
  const quickRect = async () => {
    const halfW = (20 * FEET_TO_M) / 2;
    const halfL = (20 * FEET_TO_M) / 2;
    const off = zones.length * 1.2;
    setBusy(true);
    try {
      const res = await api.createZone({
        name: newName.trim() || undefined,
        points: [[-halfW + off, -halfL], [halfW + off, -halfL], [halfW + off, halfL], [-halfW + off, halfL]],
        tile_w_ft: 1,
        tile_l_ft: 1,
      });
      setNewName("");
      useTwin.setState({ selectedZoneId: res.zone.id });
      await load();
      say(`Added "${res.zone.name}" (20×20 ft · ${res.zone.metrics.total_tiles} tiles)`);
    } catch (e: any) {
      say(e.message, true);
    } finally {
      setBusy(false);
    }
  };

  return (
    <aside className="tw-manage" aria-label="Floor Layout Editor" style={{ width: 340, maxHeight: "calc(100vh - 90px)", overflowY: "auto" }}>
      <div className="row between" style={{ marginBottom: 8 }}>
        <h3 style={{ margin: 0 }}>Floor Layout Editor</h3>
        <button className="btn ghost sm" onClick={() => { cancelDraw(); onClose(); }} aria-label="Close floor editor">✕</button>
      </div>

      <div className="card" style={{ padding: 10, marginBottom: 10 }}>
        <label className="small muted">New zone name (optional)</label>
        <input className="input" placeholder={`Zone ${zones.length + 1}`} value={newName} onChange={(e) => setNewName(e.target.value)} style={{ marginTop: 4, width: "100%" }} />
        <div className="row" style={{ gap: 6, marginTop: 8, flexWrap: "wrap" }}>
          {!drawing ? (
            <>
              <button className="btn sm primary" onClick={startDraw} disabled={busy}>Draw zone boundary</button>
              <button className="btn sm" onClick={quickRect} disabled={busy} title="Create a 20×20 ft rectangular zone">+ 20×20 ft zone</button>
            </>
          ) : (
            <>
              <button className="btn sm primary" onClick={finishDraw} disabled={busy || drawPoints.length < 3}>
                Finish Drawing ({drawPoints.length} pts)
              </button>
              <button className="btn sm" onClick={() => useTwin.setState({ drawPoints: drawPoints.slice(0, -1) })} disabled={!drawPoints.length}>Undo pt</button>
              <button className="btn sm" onClick={cancelDraw}>Cancel Drawing</button>
            </>
          )}
        </div>
        {drawing && (
          <p className="small muted" style={{ marginTop: 6, marginBottom: 0 }}>
            Click directly on the 3D floor to place polygon corners. At least 3 points are required to form a closed zone.
          </p>
        )}
      </div>

      <div style={{ marginBottom: 10 }}>
        <div className="small muted" style={{ marginBottom: 4 }}>Zones ({zones.length})</div>
        {zones.length === 0 && <div className="small faint">No zones yet. Draw a boundary on the floor to divide the arena.</div>}
        {zones.map((z) => (
          <button
            key={z.id}
            className={"tw-mrow" + (selectedZoneId === z.id ? " on" : "")}
            onClick={() => useTwin.setState({ selectedZoneId: z.id, drawing: false })}
            style={{ width: "100%", textAlign: "left", marginBottom: 4 }}
          >
            <div className="row between">
              <b><span style={{ display: "inline-block", width: 9, height: 9, borderRadius: 2, background: z.fill_color, marginRight: 6 }} />{z.name}</b>
              <span className="faint small">{z.id}</span>
            </div>
            <small>{z.metrics?.area_sqft?.toLocaleString() ?? 0} sq ft · {z.metrics?.total_tiles ?? 0} tiles ({z.tile_w_ft}×{z.tile_l_ft} ft)</small>
          </button>
        ))}
      </div>

      {selected && (
        <div className="card" style={{ padding: 10 }}>
          <div className="row between" style={{ marginBottom: 6 }}>
            <b>{selected.name}</b>
            <span className="badge blue">{selected.id}</span>
          </div>

          {m && (
            <div className="small" style={{ background: "#f3f6fa", padding: 8, borderRadius: 6, marginBottom: 8 }}>
              <div><b>Area:</b> {m.area_sqft.toLocaleString()} sq ft ({m.area_m2} m²)</div>
              <div><b>Bounds:</b> {m.width_ft} ft × {m.length_ft} ft</div>
              <div>
                <b>Tiles ({m.tile_w_ft}×{m.tile_l_ft} ft):</b>{" "}
                <span style={{ color: "#1d4ed8", fontWeight: 600 }}>{m.total_tiles} total</span>{" "}
                ({m.full_tiles} full{m.partial_tiles > 0 ? `, ${m.partial_tiles} partial` : ""})
              </div>
            </div>
          )}

          <label className="small muted">Zone Name</label>
          <input className="input" value={form.name || ""} onChange={(e) => setForm({ ...form, name: e.target.value })} style={{ width: "100%", marginBottom: 6 }} />

          <div className="row" style={{ gap: 6, marginBottom: 6 }}>
            <div style={{ flex: 1 }}>
              <label className="small muted">Width (ft)</label>
              <input className="input" type="number" step="0.5" min="1" value={form.width_ft ?? ""} onChange={(e) => setForm({ ...form, width_ft: e.target.value })} style={{ width: "100%" }} />
            </div>
            <div style={{ flex: 1 }}>
              <label className="small muted">Length (ft)</label>
              <input className="input" type="number" step="0.5" min="1" value={form.length_ft ?? ""} onChange={(e) => setForm({ ...form, length_ft: e.target.value })} style={{ width: "100%" }} />
            </div>
          </div>

          <label className="small muted">Tile size presets (ft)</label>
          <div className="row" style={{ gap: 4, marginTop: 3, marginBottom: 6 }}>
            {[1, 2, 3, 4].map((sz) => (
              <button key={sz} className={"btn sm" + (Number(form.tile_w_ft) === sz && Number(form.tile_l_ft) === sz ? " primary" : "")} onClick={() => setTilePreset(sz)}>
                {sz}×{sz} ft
              </button>
            ))}
          </div>

          <div className="row" style={{ gap: 6, marginBottom: 6 }}>
            <div style={{ flex: 1 }}>
              <label className="small muted">Tile W (ft)</label>
              <input className="input" type="number" step="0.25" min="0.25" value={form.tile_w_ft ?? 1} onChange={(e) => setForm({ ...form, tile_w_ft: e.target.value })} style={{ width: "100%" }} />
            </div>
            <div style={{ flex: 1 }}>
              <label className="small muted">Tile L (ft)</label>
              <input className="input" type="number" step="0.25" min="0.25" value={form.tile_l_ft ?? 1} onChange={(e) => setForm({ ...form, tile_l_ft: e.target.value })} style={{ width: "100%" }} />
            </div>
          </div>

          <div className="row between small" style={{ marginBottom: 6 }}>
            <label><input type="checkbox" checked={!!form.grid_visible} onChange={(e) => setForm({ ...form, grid_visible: e.target.checked })} /> Show tile grid</label>
            <input type="color" value={form.grid_color || "#2f6fed"} onChange={(e) => setForm({ ...form, grid_color: e.target.value })} title="Grid line colour" />
          </div>
          <div className="row between small" style={{ marginBottom: 6 }}>
            <span>Zone fill colour</span>
            <input type="color" value={form.fill_color || "#2f6fed"} onChange={(e) => setForm({ ...form, fill_color: e.target.value })} title="Zone tint colour" />
          </div>

          <div className="row between small" style={{ marginBottom: 4 }}>
            <label><input type="checkbox" checked={!!form.wall_visible} onChange={(e) => setForm({ ...form, wall_visible: e.target.checked })} /> Show partition walls</label>
            <input type="color" value={form.wall_color || "#64748b"} onChange={(e) => setForm({ ...form, wall_color: e.target.value })} title="Wall colour" />
          </div>
          <div className="row" style={{ gap: 6, marginBottom: 8 }}>
            <div style={{ flex: 1 }}>
              <label className="small muted">Wall H (m)</label>
              <input className="input" type="number" step="0.1" min="0.05" max="10" value={form.wall_height ?? 0.9} onChange={(e) => setForm({ ...form, wall_height: e.target.value })} style={{ width: "100%" }} />
            </div>
            <div style={{ flex: 1 }}>
              <label className="small muted">Wall T (m)</label>
              <input className="input" type="number" step="0.01" min="0.01" max="1" value={form.wall_thickness ?? 0.08} onChange={(e) => setForm({ ...form, wall_thickness: e.target.value })} style={{ width: "100%" }} />
            </div>
          </div>

          <div className="row" style={{ gap: 6, marginBottom: 10 }}>
            <button className="btn sm primary" onClick={() => saveZone()} disabled={busy} style={{ flex: 1 }}>Apply changes</button>
            <button className="btn sm" onClick={deleteZone} disabled={busy} style={{ color: "#b91c1c" }}>Delete</button>
          </div>

          {racks.length > 0 && (
            <div style={{ borderTop: "1px solid #e5e7eb", paddingTop: 8 }}>
              <div className="small muted" style={{ marginBottom: 4 }}>Associated RACs</div>
              <div style={{ display: "flex", flexDirection: "column", gap: 3 }}>
                {racks.map((r) => {
                  const checked = (selected.rac_ids || []).includes(r.id);
                  return (
                    <label key={r.id} className="small">
                      <input type="checkbox" checked={checked} onChange={(e) => toggleRac(r.id, e.target.checked)} />{" "}
                      {r.name} <span className="faint">({r.id})</span>
                    </label>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}
    </aside>
  );
}
