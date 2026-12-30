import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api.js";
import { checkZoneMove } from "./geometry";
import { useTwin } from "./store";

const FT_TO_M = 0.6096;
const M_TO_FT = 1 / FT_TO_M;

type Tool = "select" | "wall" | "boundary" | "measure" | "delete";
type Pt = [number, number]; // [x_m, z_m]
type SnapInfo = { pt: Pt; kind: "start" | "endpoint" | "grid" | "none" };
type CustomWall = { id: string; start: Pt; end: Pt; height: number; thickness: number; color: string };

const dist = (a: Pt, b: Pt) => Math.hypot(b[0] - a[0], b[1] - a[1]);
const fmtFt = (m: number) => `${(m * M_TO_FT).toFixed(1)} ft`;
const angleDeg = (a: Pt, b: Pt) => {
  const d = (Math.atan2(b[1] - a[1], b[0] - a[0]) * 180) / Math.PI;
  return Math.round(((d % 360) + 360) % 360);
};
const polyAreaSqFt = (pts: Pt[]) => {
  let s = 0;
  for (let i = 0; i < pts.length; i++) {
    const [x1, z1] = pts[i], [x2, z2] = pts[(i + 1) % pts.length];
    s += x1 * z2 - x2 * z1;
  }
  return Math.abs(s * 0.5) * M_TO_FT * M_TO_FT;
};
const ptInPoly = (x: number, z: number, pts: Pt[]) => {
  let inside = false;
  for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
    const [xi, zi] = pts[i], [xj, zj] = pts[j];
    if ((zi > z) !== (zj > z) && x < ((xj - xi) * (z - zi)) / (zj - zi || 1e-12) + xi) inside = !inside;
  }
  return inside;
};
function clippedGridLines(pts: Pt[], twM: number, tlM: number): [Pt, Pt][] {
  if (pts.length < 3 || twM < 0.05 || tlM < 0.05) return [];
  const xs = pts.map((p) => p[0]), zs = pts.map((p) => p[1]);
  const minX = Math.min(...xs), maxX = Math.max(...xs), minZ = Math.min(...zs), maxZ = Math.max(...zs);
  const segs: [Pt, Pt][] = [];
  const maxLines = 180;
  for (let i = 0; i <= Math.min(maxLines, Math.floor((maxZ - minZ) / tlM) + 1); i++) {
    const z = minZ + i * tlM;
    if (z > maxZ + 1e-4) break;
    const hits: number[] = [];
    for (let j = 0; j < pts.length; j++) {
      const [x1, z1] = pts[j], [x2, z2] = pts[(j + 1) % pts.length];
      if ((z1 <= z && z2 > z) || (z2 <= z && z1 > z)) hits.push(x1 + ((z - z1) / (z2 - z1)) * (x2 - x1));
    }
    hits.sort((a, b) => a - b);
    for (let k = 0; k + 1 < hits.length; k += 2) segs.push([[hits[k], z], [hits[k + 1], z]]);
  }
  for (let i = 0; i <= Math.min(maxLines, Math.floor((maxX - minX) / twM) + 1); i++) {
    const x = minX + i * twM;
    if (x > maxX + 1e-4) break;
    const hits: number[] = [];
    for (let j = 0; j < pts.length; j++) {
      const [x1, z1] = pts[j], [x2, z2] = pts[(j + 1) % pts.length];
      if ((x1 <= x && x2 > x) || (x2 <= x && x1 > x)) hits.push(z1 + ((x - x1) / (x2 - x1)) * (z2 - z1));
    }
    hits.sort((a, b) => a - b);
    for (let k = 0; k + 1 < hits.length; k += 2) segs.push([[x, hits[k]], [x, hits[k + 1]]]);
  }
  return segs;
}

const Ico = ({ d, s = 15 }: { d: string; s?: number }) => (
  <svg width={s} height={s} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">
    <path d={d} />
  </svg>
);

export default function FloorLayoutEditor({ onClose }: { onClose: () => void }) {
  const scene = useTwin((s: any) => s.scene);
  const loadScene = useTwin((s: any) => s.load);
  const say = useTwin((s: any) => s.say);

  const room = scene?.room || { w: 20, d: 15 };
  const zones: any[] = scene?.zones || [];
  const racks: any[] = (scene?.racks || []).filter((r: any) => r.layout?.placed);

  // Custom standalone walls (persisted via /api/twin/walls)
  const [customWalls, setCustomWalls] = useState<CustomWall[]>([]);
  useEffect(() => {
    api.walls().then((r: any) => setCustomWalls(r.walls || []), () => {});
  }, []);

  // Editor state
  const [tool, setTool] = useState<Tool>("select");
  const [gridSnap, setGridSnap] = useState(true);
  const [gridFt, setGridFt] = useState(1);
  const [draft, setDraft] = useState<Pt[]>([]);
  const [measurePts, setMeasurePts] = useState<Pt[]>([]);
  const [cursor, setCursor] = useState<Pt>([0, 0]);
  const [snapInfo, setSnapInfo] = useState<SnapInfo>({ pt: [0, 0], kind: "none" });
  const [exactLen, setExactLen] = useState("");
  const [selectedZoneId, setSelectedZoneId] = useState<string | null>(null);
  const [selectedWallId, setSelectedWallId] = useState<string | null>(null);
  const [showFloorProps, setShowFloorProps] = useState(false);
  const [editFloorVerts, setEditFloorVerts] = useState(false);
  const [floorForm, setFloorForm] = useState<any>({});
  const [busy, setBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [deletePrompt, setDeletePrompt] = useState<{ zone: any; racs: any[]; reassignTo: string } | null>(null);

  useEffect(() => {
    const fl = scene?.floor || room;
    if (fl) {
      setFloorForm({
        shape: fl.shape || "rectangle",
        unit: fl.unit || "ft",
        width: fl.width ?? 20,
        length: fl.length ?? 15,
        thickness: fl.thickness ?? 0.15,
        elevation: fl.elevation ?? 0.0,
        floor_color: fl.floor_color || "#d9e0e8",
        material: fl.material || "matte",
        opacity: fl.opacity ?? 1.0,
        wall_visible: fl.wall_visible !== false,
        points: fl.points || null,
      });
    }
  }, [scene?.floor]); // eslint-disable-line

  const currentFloorPts: Pt[] = useMemo(() => {
    if (Array.isArray(floorForm.points) && floorForm.points.length >= 3) return floorForm.points;
    if (Array.isArray(room.points) && room.points.length >= 3) return room.points;
    const hw = Number(room.w || 20) / 2, hd = Number(room.d || 15) / 2;
    return [[-hw, -hd], [hw, -hd], [hw, hd], [-hw, hd]];
  }, [floorForm.points, room.points, room.w, room.d]);

  const applyFloorShapePreset = (shape: "rectangle" | "square" | "l_shape" | "t_shape") => {
    const w = Number(floorForm.width || room.w || 20);
    const l = shape === "square" ? w : Number(floorForm.length || room.d || 15);
    const hw = w / 2, hl = l / 2;
    let pts: Pt[] | null = null;
    if (shape === "l_shape") {
      pts = [[-hw, -hl], [hw, -hl], [hw, 0], [0, 0], [0, hl], [-hw, hl]];
    } else if (shape === "t_shape") {
      pts = [[-hw, -hl], [hw, -hl], [hw, -hl * 0.2], [hw * 0.35, -hl * 0.2], [hw * 0.35, hl], [-hw * 0.35, hl], [-hw * 0.35, -hl * 0.2], [-hw, -hl * 0.2]];
    } else {
      pts = null;
    }
    setFloorForm((f: any) => ({ ...f, shape, width: w, length: l, points: pts }));
    setEditFloorVerts(!!pts);
  };

  const saveFloorConfig = async () => {
    setBusy(true);
    try {
      const payload: any = {
        shape: floorForm.shape || "rectangle",
        unit: floorForm.unit || "ft",
        width: Number(floorForm.width),
        length: Number(floorForm.length),
        thickness: Number(floorForm.thickness),
        elevation: Number(floorForm.elevation),
        floor_color: floorForm.floor_color || "#d9e0e8",
        material: floorForm.material || "matte",
        opacity: Number(floorForm.opacity ?? 1.0),
        wall_visible: !!floorForm.wall_visible,
        points: floorForm.points || null,
      };
      const res = await api.saveFloor(payload);
      await loadScene();
      setEditFloorVerts(false);
      setStatusMsg(`Floor saved (${res.floor.shape}, ${res.floor.area_sqft?.toLocaleString() ?? ""} sq ft).`);
      say("Floor geometry saved");
    } catch (e: any) {
      setStatusMsg(e.message);
      say(e.message, true);
    } finally {
      setBusy(false);
    }
  };

  // Camera (orthographic pan & zoom in pixels per metre)
  const svgRef = useRef<SVGSVGElement | null>(null);
  const [cam, setCam] = useState({ cx: 0, cz: 0, ppm: 36 });
  const [panning, setPanning] = useState<{ sx: number; sy: number; cx: number; cz: number } | null>(null);
  const [drag, setDrag] = useState<
    | null
    | { kind: "wall"; wallId: string; end: "start" | "end" }
    | { kind: "zoneVert"; zoneId: string; index: number }
    | { kind: "zoneMove"; zoneId: string; origPts: Pt[]; startWorld: Pt; previewPts: Pt[]; ok: boolean; why: string }
    | { kind: "floorVert"; index: number }
  >(null);

  // Undo / Redo history for custom walls (and zone point snapshots)
  type SnapState = { walls: CustomWall[] };
  const [undoStack, setUndoStack] = useState<SnapState[]>([]);
  const [redoStack, setRedoStack] = useState<SnapState[]>([]);

  const pushHistory = useCallback((walls: CustomWall[]) => {
    setUndoStack((u) => [...u.slice(-24), { walls: JSON.parse(JSON.stringify(walls)) }]);
    setRedoStack([]);
  }, []);

  const persistWalls = useCallback(async (next: CustomWall[]) => {
    setCustomWalls(next);
    try {
      await api.saveWalls(next);
      await loadScene();
    } catch (e: any) {
      say(e.message, true);
    }
  }, [loadScene, say]);

  const handleUndo = useCallback(async () => {
    if (draft.length > 0) {
      setDraft((d) => d.slice(0, -1));
      return;
    }
    if (!undoStack.length) return;
    const prev = undoStack[undoStack.length - 1];
    setRedoStack((r) => [...r, { walls: JSON.parse(JSON.stringify(customWalls)) }]);
    setUndoStack((u) => u.slice(0, -1));
    await persistWalls(prev.walls);
    setStatusMsg("Undid last wall change.");
  }, [draft.length, undoStack, customWalls, persistWalls]);

  const handleRedo = useCallback(async () => {
    if (!redoStack.length) return;
    const next = redoStack[redoStack.length - 1];
    setUndoStack((u) => [...u, { walls: JSON.parse(JSON.stringify(customWalls)) }]);
    setRedoStack((r) => r.slice(0, -1));
    await persistWalls(next.walls);
    setStatusMsg("Redid wall change.");
  }, [redoStack, customWalls, persistWalls]);

  const fitView = useCallback(() => {
    const el = svgRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const pad = 1.25;
    const ppm = Math.max(10, Math.min(rect.width / (room.w * pad), rect.height / (room.d * pad)));
    setCam({ cx: 0, cz: 0, ppm });
  }, [room.w, room.d]);

  useEffect(() => {
    const t = setTimeout(fitView, 40);
    return () => clearTimeout(t);
  }, [fitView]);

  // All snappable endpoints from zones + custom walls
  const snapPoints = useMemo<Pt[]>(() => {
    const pts: Pt[] = [];
    for (const z of zones) for (const p of z.points || []) pts.push([p[0], p[1]]);
    for (const w of customWalls) {
      pts.push(w.start, w.end);
    }
    return pts;
  }, [zones, customWalls]);

  const screenToWorld = useCallback((clientX: number, clientY: number): Pt => {
    const el = svgRef.current;
    if (!el) return [0, 0];
    const r = el.getBoundingClientRect();
    const sx = clientX - r.left - r.width / 2;
    const sy = clientY - r.top - r.height / 2;
    return [cam.cx + sx / cam.ppm, cam.cz + sy / cam.ppm];
  }, [cam]);

  const worldToScreen = useCallback((x: number, z: number): Pt => {
    const el = svgRef.current;
    const w = el ? el.clientWidth : 900;
    const h = el ? el.clientHeight : 600;
    return [w / 2 + (x - cam.cx) * cam.ppm, h / 2 + (z - cam.cz) * cam.ppm];
  }, [cam]);

  const applySnap = useCallback((raw: Pt, shiftKey = false): SnapInfo => {
    let pt: Pt = [raw[0], raw[1]];
    // Orthogonal lock when holding Shift while drawing
    if (shiftKey && draft.length > 0) {
      const prev = draft[draft.length - 1];
      if (Math.abs(pt[0] - prev[0]) >= Math.abs(pt[1] - prev[1])) pt = [pt[0], prev[1]];
      else pt = [prev[0], pt[1]];
    }
    const tol = Math.max(0.22, 12 / cam.ppm);
    // 1. Snap to draft start point (to close loop!)
    if (draft.length >= 3 && dist(pt, draft[0]) <= tol * 1.4) {
      return { pt: [draft[0][0], draft[0][1]], kind: "start" };
    }
    // 2. Snap to existing wall/zone endpoints
    for (const sp of snapPoints) {
      if (dist(pt, sp) <= tol) return { pt: [sp[0], sp[1]], kind: "endpoint" };
    }
    // 3. Snap to grid intersections
    if (gridSnap) {
      const step = gridFt * FT_TO_M;
      return { pt: [Math.round(pt[0] / step) * step, Math.round(pt[1] / step) * step], kind: "grid" };
    }
    return { pt: [Number(pt[0].toFixed(3)), Number(pt[1].toFixed(3))], kind: "none" };
  }, [cam.ppm, draft, gridFt, gridSnap, snapPoints]);

  // Finish drawing: either auto-create a Zone (closed loop / boundary tool) or save custom walls
  const finishDrawing = useCallback(async (forceClose = false) => {
    if (draft.length < 2) {
      setDraft([]);
      return;
    }
    const isClosed = forceClose || tool === "boundary" || (draft.length >= 3 && dist(draft[0], draft[draft.length - 1]) < 0.05);
    if (isClosed) {
      const poly = dist(draft[0], draft[draft.length - 1]) < 0.05 ? draft.slice(0, -1) : draft;
      if (poly.length < 3) {
        setStatusMsg("Need at least 3 distinct points to create a closed zone.");
        setDraft([]);
        return;
      }
      if (polyAreaSqFt(poly) < 1) {
        setStatusMsg("Enclosed area is too small to form a valid zone.");
        setDraft([]);
        return;
      }
      setBusy(true);
      try {
        const res = await api.createZone({ points: poly, tile_w_ft: 1, tile_l_ft: 1 });
        setDraft([]);
        setSelectedZoneId(res.zone.id);
        setSelectedWallId(null);
        await loadScene();
        setTool("select");
        const msg = `Created "${res.zone.name}" (${res.zone.metrics.area_sqft} sq ft · ${res.zone.metrics.total_tiles} tiles).`;
        setStatusMsg(msg);
        say(msg);
      } catch (e: any) {
        setStatusMsg(e.message);
        say(e.message, true);
      } finally {
        setBusy(false);
      }
      return;
    }

    // Open wall polyline -> save as persistent partition walls
    pushHistory(customWalls);
    const added: CustomWall[] = [];
    const base = customWalls.length;
    for (let i = 0; i < draft.length - 1; i++) {
      if (dist(draft[i], draft[i + 1]) < 0.05) continue;
      added.push({
        id: `CW${Date.now().toString(36)}_${base + i}`,
        start: draft[i],
        end: draft[i + 1],
        height: 0.9,
        thickness: 0.08,
        color: "#475569",
      });
    }
    setDraft([]);
    await persistWalls([...customWalls, ...added]);
    const msg = `Saved ${added.length} partition wall(s). Close a loop to automatically create a zone.`;
    setStatusMsg(msg);
    say(msg);
  }, [draft, tool, customWalls, pushHistory, persistWalls, loadScene, say]);

  // Apply exact numeric length while drawing
  const commitExactLength = useCallback(() => {
    const valFt = parseFloat(exactLen);
    if (!Number.isFinite(valFt) || valFt <= 0 || draft.length === 0) return;
    const prev = draft[draft.length - 1];
    const lenM = valFt * FT_TO_M;
    let dx = cursor[0] - prev[0], dz = cursor[1] - prev[1];
    const mag = Math.hypot(dx, dz);
    if (mag < 1e-4) { dx = 1; dz = 0; } else { dx /= mag; dz /= mag; }
    const nextPt: Pt = [Number((prev[0] + dx * lenM).toFixed(4)), Number((prev[1] + dz * lenM).toFixed(4))];
    setDraft((d) => [...d, nextPt]);
    setExactLen("");
    setStatusMsg(`Added exact ${valFt} ft wall segment.`);
  }, [exactLen, draft, cursor]);

  // Delete selected object with confirmation (and safe RAC reassignment warning when a zone has RACs)
  const deleteSelected = useCallback(async () => {
    if (selectedZoneId) {
      const z = zones.find((x) => x.id === selectedZoneId);
      if (!z) return;
      const allRacs: any[] = scene?.racks || [];
      const linkedIds = new Set<string>(z.rac_ids || []);
      for (const r of allRacs) {
        if (r.layout?.zone_id === z.id) linkedIds.add(r.id);
      }
      const linkedRacs = [...linkedIds].map((id) => allRacs.find((r) => r.id === id) || { id, name: id });
      if (linkedRacs.length > 0) {
        const other = zones.find((x) => x.id !== z.id);
        setDeletePrompt({ zone: z, racs: linkedRacs, reassignTo: other ? other.id : "" });
        return;
      }
      if (!window.confirm(`Delete zone "${z.name}"?\n\nYour RACs, machines, persons and power connections will NOT be deleted.`)) return;
      setBusy(true);
      try {
        await api.deleteZone(selectedZoneId);
        setSelectedZoneId(null);
        await loadScene();
        say(`Deleted zone "${z.name}". Infrastructure preserved.`);
      } catch (e: any) { say(e.message, true); } finally { setBusy(false); }
    } else if (selectedWallId) {
      if (!window.confirm("Delete the selected partition wall?")) return;
      pushHistory(customWalls);
      await persistWalls(customWalls.filter((w) => w.id !== selectedWallId));
      setSelectedWallId(null);
      say("Wall deleted.");
    }
  }, [selectedZoneId, selectedWallId, zones, scene?.racks, customWalls, pushHistory, persistWalls, loadScene, say]);

  const confirmDeleteZone = useCallback(async () => {
    if (!deletePrompt) return;
    setBusy(true);
    try {
      await api.deleteZone(deletePrompt.zone.id, deletePrompt.reassignTo || undefined);
      setSelectedZoneId(null);
      setDeletePrompt(null);
      await loadScene();
      say(deletePrompt.reassignTo
        ? `Deleted zone "${deletePrompt.zone.name}" and reassigned ${deletePrompt.racs.length} RAC(s).`
        : `Deleted zone "${deletePrompt.zone.name}". Associated RAC(s) were preserved and detached.`);
    } catch (e: any) { say(e.message, true); } finally { setBusy(false); }
  }, [deletePrompt, loadScene, say]);

  // Keyboard shortcuts
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") {
        if (e.key === "Escape") (e.target as HTMLElement).blur();
        return;
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); handleUndo(); }
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") { e.preventDefault(); handleRedo(); }
      else if (e.key === "Escape") { if (drag) { setDrag(null); setStatusMsg("Move cancelled."); } else { setDraft([]); setMeasurePts([]); setTool("select"); } }
      else if (e.key === "Enter" && draft.length >= 2) { e.preventDefault(); finishDrawing(); }
      else if (e.key === "Delete" || e.key === "Backspace") { if (selectedZoneId || selectedWallId) { e.preventDefault(); deleteSelected(); } }
      else if (e.key.toLowerCase() === "w") setTool("wall");
      else if (e.key.toLowerCase() === "b") setTool("boundary");
      else if (e.key.toLowerCase() === "v") setTool("select");
      else if (e.key.toLowerCase() === "m") { setTool("measure"); setMeasurePts([]); }
      else if (/^[0-9.]$/.test(e.key) && (tool === "wall" || tool === "boundary") && draft.length > 0) {
        setExactLen((s) => s + e.key);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [draft.length, finishDrawing, handleUndo, handleRedo, deleteSelected, selectedZoneId, selectedWallId, tool]);

  // Mouse handlers on SVG canvas
  const onWheel = (e: React.WheelEvent) => {
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.15 : 1 / 1.15;
    const before = screenToWorld(e.clientX, e.clientY);
    const nextPpm = Math.max(8, Math.min(220, cam.ppm * factor));
    const el = svgRef.current!;
    const r = el.getBoundingClientRect();
    const sx = e.clientX - r.left - r.width / 2;
    const sy = e.clientY - r.top - r.height / 2;
    setCam({ cx: before[0] - sx / nextPpm, cz: before[1] - sy / nextPpm, ppm: nextPpm });
  };

  const onPointerDown = (e: React.PointerEvent) => {
    if (e.button === 1 || e.button === 2 || (e.button === 0 && e.altKey)) {
      e.preventDefault();
      setPanning({ sx: e.clientX, sy: e.clientY, cx: cam.cx, cz: cam.cz });
      return;
    }
    if (e.button !== 0) return;
    const raw = screenToWorld(e.clientX, e.clientY);
    const sn = applySnap(raw, e.shiftKey);

    if (tool === "wall" || tool === "boundary") {
      if (sn.kind === "start" && draft.length >= 3) {
        finishDrawing(true);
        return;
      }
      setDraft((d) => [...d, sn.pt]);
      return;
    }
    if (tool === "measure") {
      setMeasurePts((m) => (m.length >= 2 ? [sn.pt] : [...m, sn.pt]));
      return;
    }
    if (tool === "select") {
      const hit = [...zones].reverse().find((z) => ptInPoly(raw[0], raw[1], z.points || []));
      if (hit) {
        setSelectedZoneId(hit.id); setSelectedWallId(null);
        setDrag({ kind: "zoneMove", zoneId: hit.id, origPts: hit.points, startWorld: raw, previewPts: hit.points, ok: true, why: "" });
      } else { setSelectedZoneId(null); setSelectedWallId(null); }
    }
  };

  const onPointerMove = (e: React.PointerEvent) => {
    if (panning) {
      const dx = (e.clientX - panning.sx) / cam.ppm;
      const dz = (e.clientY - panning.sy) / cam.ppm;
      setCam((c) => ({ ...c, cx: panning.cx - dx, cz: panning.cz - dz }));
      return;
    }
    const raw = screenToWorld(e.clientX, e.clientY);
    const sn = applySnap(raw, e.shiftKey);
    setCursor(sn.pt);
    setSnapInfo(sn);

    if (drag?.kind === "wall") {
      setCustomWalls((ws) => ws.map((w) => (w.id === drag.wallId ? { ...w, [drag.end]: sn.pt } : w)));
    } else if (drag?.kind === "zoneMove") {
      const others = zones.filter((z) => z.id !== drag.zoneId);
      const res = checkZoneMove(drag.origPts, raw[0] - drag.startWorld[0], raw[1] - drag.startWorld[1], room, others, gridSnap ? gridFt * FT_TO_M : 0.01);
      setDrag({ ...drag, previewPts: res.moved, ok: res.ok, why: res.why });
    } else if (drag?.kind === "floorVert") {
      setFloorForm((f: any) => {
        const base = Array.isArray(f.points) && f.points.length >= 3 ? [...f.points] : currentFloorPts.map((p) => [...p] as Pt);
        base[drag.index] = sn.pt;
        return { ...f, shape: "polygon", points: base };
      });
    }
  };

  const onPointerUp = async () => {
    if (panning) { setPanning(null); return; }
    if (drag?.kind === "wall") {
      const d = drag;
      setDrag(null);
      await persistWalls(customWalls);
      setStatusMsg(`Updated wall ${d.wallId} endpoint.`);
    } else if (drag?.kind === "zoneVert") {
      const d = drag;
      setDrag(null);
      const z = zones.find((x) => x.id === d.zoneId);
      if (z) {
        const nextPts = z.points.map((p: Pt, i: number) => (i === d.index ? cursor : p));
        try {
          await api.updateZone(z.id, { points: nextPts });
          await loadScene();
          setStatusMsg(`Reshaped "${z.name}".`);
        } catch (err: any) { say(err.message, true); }
      }
    } else if (drag?.kind === "zoneMove") {
      const d = drag;
      setDrag(null);
      const movedDist = Math.hypot(d.previewPts[0][0] - d.origPts[0][0], d.previewPts[0][1] - d.origPts[0][1]);
      if (movedDist < 0.02) return;
      if (!d.ok) { setStatusMsg(d.why || "Invalid zone drop location."); say(d.why || "Invalid zone drop location.", true); return; }
      try {
        await api.updateZone(d.zoneId, { points: d.previewPts });
        await loadScene();
        setStatusMsg("Zone repositioned.");
      } catch (err: any) { say(err.message, true); }
    } else if (drag?.kind === "floorVert") {
      setDrag(null);
      setStatusMsg("Moved floor corner. Click 'Save Floor' to apply to the 3D Digital Twin.");
    }
  };

  // Selected items
  const selectedZone = zones.find((z) => z.id === selectedZoneId) || null;
  const selectedWall = customWalls.find((w) => w.id === selectedWallId) || null;

  const [zForm, setZForm] = useState<any>({});
  useEffect(() => {
    if (selectedZone) {
      setZForm({
        name: selectedZone.name,
        width_ft: selectedZone.metrics?.width_ft ?? 10,
        length_ft: selectedZone.metrics?.length_ft ?? 10,
        tile_w_ft: selectedZone.tile_w_ft ?? 1,
        tile_l_ft: selectedZone.tile_l_ft ?? 1,
        grid_visible: selectedZone.grid_visible !== false,
        grid_color: selectedZone.grid_color || "#2563eb",
        fill_color: selectedZone.fill_color || "#2563eb",
        wall_visible: selectedZone.wall_visible !== false,
        wall_height: selectedZone.wall_height ?? 0.9,
        wall_thickness: selectedZone.wall_thickness ?? 0.08,
        wall_color: selectedZone.wall_color || "#475569",
      });
    }
  }, [selectedZone?.id, selectedZone?.updated_at]); // eslint-disable-line

  const saveZonePatch = async (patch: any) => {
    if (!selectedZone) return;
    setBusy(true);
    try {
      const r = await api.updateZone(selectedZone.id, patch);
      await loadScene();
      setStatusMsg(`Updated "${r.zone.name}" (${r.zone.metrics.total_tiles} tiles).`);
    } catch (e: any) { say(e.message, true); } finally { setBusy(false); }
  };

  const updateWallLength = async (newLenFt: number) => {
    if (!selectedWall || !Number.isFinite(newLenFt) || newLenFt <= 0) return;
    const dx = selectedWall.end[0] - selectedWall.start[0], dz = selectedWall.end[1] - selectedWall.start[1];
    const cur = Math.hypot(dx, dz) || 1;
    const lm = newLenFt * FT_TO_M;
    const nextEnd: Pt = [Number((selectedWall.start[0] + (dx / cur) * lm).toFixed(4)), Number((selectedWall.start[1] + (dz / cur) * lm).toFixed(4))];
    pushHistory(customWalls);
    await persistWalls(customWalls.map((w) => (w.id === selectedWall.id ? { ...w, end: nextEnd } : w)));
    setStatusMsg(`Set wall length to ${newLenFt} ft.`);
  };

  // Floor grid lines in SVG coordinates
  const floorGrid = useMemo(() => {
    const step = gridFt * FT_TO_M;
    const halfW = room.w / 2, halfD = room.d / 2;
    const lines: { x1: number; z1: number; x2: number; z2: number; major: boolean }[] = [];
    for (let x = Math.ceil(-halfW / step) * step; x <= halfW + 1e-4; x += step) {
      lines.push({ x1: x, z1: -halfD, x2: x, z2: halfD, major: Math.abs(Math.round(x / (step * 5)) * step * 5 - x) < 1e-3 });
    }
    for (let z = Math.ceil(-halfD / step) * step; z <= halfD + 1e-4; z += step) {
      lines.push({ x1: -halfW, z1: z, x2: halfW, z2: z, major: Math.abs(Math.round(z / (step * 5)) * step * 5 - z) < 1e-3 });
    }
    return lines;
  }, [room.w, room.d, gridFt]);

  const toPtStr = (pts: Pt[]) => pts.map((p) => { const [x, y] = worldToScreen(p[0], p[1]); return `${x},${y}`; }).join(" ");
  const [fTLx, fTLy] = worldToScreen(-room.w / 2, -room.d / 2);
  const [fBRx, fBRy] = worldToScreen(room.w / 2, room.d / 2);
  const previewStart = draft.length > 0 ? draft[draft.length - 1] : null;
  const previewLen = previewStart ? dist(previewStart, cursor) : 0;
  const previewAng = previewStart ? angleDeg(previewStart, cursor) : 0;

  return (
    <div style={{ position: "fixed", inset: 0, zIndex: 1000, background: "#f1f5f9", display: "flex", flexDirection: "column", fontFamily: "Inter, system-ui, sans-serif", color: "#0f172a" }}>
      {/* Top Toolbar */}
      <header style={{ height: 52, background: "#fff", borderBottom: "1px solid #e2e8f0", display: "flex", alignItems: "center", gap: 6, padding: "0 12px", boxShadow: "0 1px 2px rgba(0,0,0,0.04)", flexShrink: 0 }}>
        <b style={{ fontSize: 14, marginRight: 8, whiteSpace: "nowrap" }}>Floor Layout Editor</b>
        <span style={{ width: 1, height: 22, background: "#e2e8f0", margin: "0 4px" }} />
        {([
          ["select", "Select (V)", "M5 3l14 9-6 2-3 6z"],
          ["wall", "Draw Wall (W)", "M3 17L17 3l4 4L7 21H3z"],
          ["boundary", "Draw Boundary (B)", "M4 6l8-3 8 5-2 11-11 2z"],
          ["measure", "Measure (M)", "M3 17l14-14 4 4L7 21H3v-4z"],
        ] as [Tool, string, string][]).map(([id, tip, path]) => (
          <button
            key={id}
            title={tip}
            onClick={() => { setTool(id); setDraft([]); setMeasurePts([]); }}
            style={{
              display: "flex", alignItems: "center", gap: 5, padding: "6px 10px", fontSize: 12, fontWeight: 600,
              borderRadius: 6, border: "1px solid " + (tool === id ? "#2563eb" : "#e2e8f0"),
              background: tool === id ? "#eff6ff" : "#fff", color: tool === id ? "#1d4ed8" : "#334155", cursor: "pointer",
            }}
          >
            <Ico d={path} />{id === "select" ? "Select" : id === "wall" ? "Draw Wall" : id === "boundary" ? "Draw Boundary" : "Measure"}
          </button>
        ))}
        <button title="Delete selected (Delete)" onClick={deleteSelected} disabled={!selectedZoneId && !selectedWallId}
          style={{ padding: "6px 9px", fontSize: 12, borderRadius: 6, border: "1px solid #e2e8f0", background: "#fff", color: (selectedZoneId || selectedWallId) ? "#b91c1c" : "#94a3b8", cursor: (selectedZoneId || selectedWallId) ? "pointer" : "not-allowed" }}>
          Delete
        </button>
        <span style={{ width: 1, height: 22, background: "#e2e8f0", margin: "0 4px" }} />
        <button title="Undo (Ctrl+Z)" onClick={handleUndo} disabled={!undoStack.length && !draft.length}
          style={{ padding: "6px 9px", fontSize: 12, borderRadius: 6, border: "1px solid #e2e8f0", background: "#fff", cursor: "pointer" }}>Undo</button>
        <button title="Redo (Ctrl+Y)" onClick={handleRedo} disabled={!redoStack.length}
          style={{ padding: "6px 9px", fontSize: 12, borderRadius: 6, border: "1px solid #e2e8f0", background: "#fff", cursor: "pointer" }}>Redo</button>
        <span style={{ width: 1, height: 22, background: "#e2e8f0", margin: "0 4px" }} />
        <button title="Toggle Grid Snap" onClick={() => setGridSnap((s) => !s)}
          style={{ padding: "6px 9px", fontSize: 12, fontWeight: 600, borderRadius: 6, border: "1px solid " + (gridSnap ? "#2563eb" : "#e2e8f0"), background: gridSnap ? "#eff6ff" : "#fff", color: gridSnap ? "#1d4ed8" : "#64748b", cursor: "pointer" }}>
          Snap {gridSnap ? "ON" : "OFF"}
        </button>
        <select value={gridFt} onChange={(e) => setGridFt(Number(e.target.value))} title="Grid spacing (feet)"
          style={{ padding: "5px 6px", fontSize: 12, borderRadius: 6, border: "1px solid #e2e8f0", background: "#fff" }}>
          {[0.5, 1, 2, 4].map((v) => <option key={v} value={v}>{v} ft grid</option>)}
        </select>
        <button title="Zoom In" onClick={() => setCam((c) => ({ ...c, ppm: Math.min(220, c.ppm * 1.25) }))}
          style={{ padding: "6px 9px", fontSize: 13, borderRadius: 6, border: "1px solid #e2e8f0", background: "#fff", cursor: "pointer" }}>+</button>
        <button title="Zoom Out" onClick={() => setCam((c) => ({ ...c, ppm: Math.max(8, c.ppm / 1.25) }))}
          style={{ padding: "6px 9px", fontSize: 13, borderRadius: 6, border: "1px solid #e2e8f0", background: "#fff", cursor: "pointer" }}>−</button>
        <button title="Reset View" onClick={fitView}
          style={{ padding: "6px 9px", fontSize: 12, borderRadius: 6, border: "1px solid #e2e8f0", background: "#fff", cursor: "pointer" }}>Reset View</button>
        <button title="Configure Floor Dimensions, Shape & Material" onClick={() => { setShowFloorProps((v) => !v); setSelectedZoneId(null); setSelectedWallId(null); }}
          style={{ padding: "6px 10px", fontSize: 12, fontWeight: 600, borderRadius: 6, border: "1px solid " + (showFloorProps ? "#2563eb" : "#e2e8f0"), background: showFloorProps ? "#eff6ff" : "#fff", color: showFloorProps ? "#1d4ed8" : "#334155", cursor: "pointer" }}>
          Floor Properties
        </button>
        <div style={{ flex: 1 }} />
        {draft.length > 0 && (
          <>
            <button onClick={() => finishDrawing(false)} disabled={busy}
              style={{ padding: "6px 12px", fontSize: 12, fontWeight: 600, borderRadius: 6, border: "none", background: "#16a34a", color: "#fff", cursor: "pointer" }}>
              Finish ({draft.length} pts)
            </button>
            <button onClick={() => setDraft([])}
              style={{ padding: "6px 10px", fontSize: 12, borderRadius: 6, border: "1px solid #e2e8f0", background: "#fff", cursor: "pointer" }}>Cancel</button>
          </>
        )}
        <button onClick={onClose}
          style={{ padding: "6px 14px", fontSize: 12, fontWeight: 600, borderRadius: 6, border: "none", background: "#2563eb", color: "#fff", cursor: "pointer", whiteSpace: "nowrap" }}>
          ← Back to 3D View
        </button>
      </header>

      {/* Main Workspace */}
      <div style={{ flex: 1, display: "flex", minHeight: 0 }}>
        {/* Top-down Orthographic SVG Canvas */}
        <div style={{ flex: 1, position: "relative", overflow: "hidden" }}>
          <svg
            ref={svgRef}
            onWheel={onWheel}
            onPointerDown={onPointerDown}
            onPointerMove={onPointerMove}
            onPointerUp={onPointerUp}
            onDoubleClick={() => (tool === "wall" || tool === "boundary") && draft.length >= 2 && finishDrawing(tool === "boundary")}
            onContextMenu={(e) => e.preventDefault()}
            style={{ width: "100%", height: "100%", display: "block", cursor: panning ? "grabbing" : tool === "select" ? "default" : "crosshair", userSelect: "none" }}
          >
            {/* Floor slab (polygon or rectangle; no global grid — grids appear only inside individual zones) */}
            {Array.isArray(floorForm.points) && floorForm.points.length >= 3 ? (
              <polygon points={toPtStr(floorForm.points)} fill={floorForm.floor_color || "#ffffff"} fillOpacity={Math.max(0.3, Number(floorForm.opacity ?? 1))} stroke={editFloorVerts ? "#2563eb" : "#64748b"} strokeWidth={editFloorVerts ? 2.5 : 2} />
            ) : (
              <rect x={fTLx} y={fTLy} width={fBRx - fTLx} height={fBRy - fTLy} fill={floorForm.floor_color || "#ffffff"} fillOpacity={Math.max(0.3, Number(floorForm.opacity ?? 1))} stroke={editFloorVerts ? "#2563eb" : "#94a3b8"} strokeWidth={editFloorVerts ? 2.5 : 2} />
            )}
            {editFloorVerts && currentFloorPts.map((p, i) => {
              const [px, py] = worldToScreen(p[0], p[1]);
              return <circle key={"fv" + i} cx={px} cy={py} r={7} fill="#fff" stroke="#2563eb" strokeWidth={2.5} style={{ cursor: "move" }}
                onPointerDown={(e) => { e.stopPropagation(); setDrag({ kind: "floorVert", index: i }); }} />;
            })}
            {/* Floor dimension labels */}
            <text x={(fTLx + fBRx) / 2} y={fTLy - 10} textAnchor="middle" fontSize={12} fontWeight={600} fill="#475569">{fmtFt(room.w)}</text>
            <text x={fTLx - 12} y={(fTLy + fBRy) / 2} textAnchor="middle" fontSize={12} fontWeight={600} fill="#475569" transform={`rotate(-90 ${fTLx - 12} ${(fTLy + fBRy) / 2})`}>{fmtFt(room.d)}</text>

            {/* Zones + clipped tile grids */}
            {zones.map((z) => {
              const sel = z.id === selectedZoneId;
              const isMoving = drag?.kind === "zoneMove" && drag.zoneId === z.id;
              const pts: Pt[] = isMoving ? drag.previewPts : (z.points || []);
              const twM = Number(z.tile_w_ft || 1) * FT_TO_M;
              const tlM = Number(z.tile_l_ft || 1) * FT_TO_M;
              const segs = z.grid_visible ? clippedGridLines(pts, twM, tlM) : [];
              const cxM = pts.reduce((s, p) => s + p[0], 0) / (pts.length || 1);
              const czM = pts.reduce((s, p) => s + p[1], 0) / (pts.length || 1);
              const [cx, cy] = worldToScreen(cxM, czM);
              const strokeCol = isMoving ? (drag.ok ? "#2563eb" : "#dc2626") : (sel ? "#2563eb" : (z.wall_color || "#475569"));
              const fillCol = isMoving && !drag.ok ? "#dc2626" : (z.fill_color || "#2563eb");
              return (
                <g key={z.id} style={{ cursor: tool === "select" ? "move" : "default" }} onClick={(e) => { if (tool === "select") { e.stopPropagation(); setSelectedZoneId(z.id); setSelectedWallId(null); } }}>
                  <polygon points={toPtStr(pts)} fill={fillCol} fillOpacity={isMoving ? 0.25 : sel ? 0.2 : 0.1} stroke={strokeCol} strokeWidth={sel || isMoving ? 3 : Math.max(2, (z.wall_thickness || 0.08) * cam.ppm)} />
                  {segs.map(([a, b], idx) => {
                    const [x1, y1] = worldToScreen(a[0], a[1]), [x2, y2] = worldToScreen(b[0], b[1]);
                    return <line key={idx} x1={x1} y1={y1} x2={x2} y2={y2} stroke={z.grid_color || "#2563eb"} strokeOpacity={sel ? 0.65 : 0.35} strokeWidth={0.9} />;
                  })}
                  <g transform={`translate(${cx}, ${cy})`} style={{ pointerEvents: "none" }}>
                    <rect x={-64} y={-18} width={128} height={36} rx={6} fill={sel ? "#1d4ed8" : "rgba(255,255,255,0.92)"} stroke={sel ? "#1d4ed8" : (z.fill_color || "#2563eb")} strokeWidth={1} />
                    <text textAnchor="middle" y={-3} fontSize={11} fontWeight={700} fill={sel ? "#fff" : "#0f172a"}>{z.name}</text>
                    <text textAnchor="middle" y={11} fontSize={10} fill={sel ? "#dbeafe" : "#475569"}>{z.metrics?.area_sqft ?? 0} sq ft · {z.metrics?.total_tiles ?? 0} tiles</text>
                  </g>
                  {sel && tool === "select" && (z.points || []).map((p: Pt, i: number) => {
                    const [px, py] = worldToScreen(p[0], p[1]);
                    return <circle key={i} cx={px} cy={py} r={6} fill="#fff" stroke="#2563eb" strokeWidth={2.5} style={{ cursor: "move" }}
                      onPointerDown={(e) => { e.stopPropagation(); setDrag({ kind: "zoneVert", zoneId: z.id, index: i }); }} />;
                  })}
                </g>
              );
            })}

            {/* Existing RAC footprints (preserved, read-only reference) */}
            {racks.map((r) => {
              const L = r.layout;
              const rw = (L.rotation % 180 === 0 ? 0.6 : 1.0) * cam.ppm;
              const rd = (L.rotation % 180 === 0 ? 1.0 : 0.6) * cam.ppm;
              const [rx, ry] = worldToScreen(L.x, L.z);
              return (
                <g key={r.id} style={{ pointerEvents: "none" }}>
                  <rect x={rx - rw / 2} y={ry - rd / 2} width={rw} height={rd} fill="#1e293b" fillOpacity={0.85} stroke="#0f172a" rx={2} />
                  <text x={rx} y={ry + 3} textAnchor="middle" fontSize={9} fill="#fff" fontWeight={600}>{r.name}</text>
                </g>
              );
            })}

            {/* Standalone custom partition walls */}
            {customWalls.map((w) => {
              const [x1, y1] = worldToScreen(w.start[0], w.start[1]), [x2, y2] = worldToScreen(w.end[0], w.end[1]);
              const sel = w.id === selectedWallId;
              return (
                <g key={w.id} onClick={(e) => { if (tool === "select" || tool === "delete") { e.stopPropagation(); setSelectedWallId(w.id); setSelectedZoneId(null); } }}>
                  <line x1={x1} y1={y1} x2={x2} y2={y2} stroke="transparent" strokeWidth={14} style={{ cursor: "pointer" }} />
                  <line x1={x1} y1={y1} x2={x2} y2={y2} stroke={sel ? "#2563eb" : w.color} strokeWidth={Math.max(3, w.thickness * cam.ppm)} strokeLinecap="round" />
                  <text x={(x1 + x2) / 2} y={(y1 + y2) / 2 - 7} textAnchor="middle" fontSize={10} fontWeight={600} fill={sel ? "#1d4ed8" : "#475569"} style={{ pointerEvents: "none" }}>{fmtFt(dist(w.start, w.end))}</text>
                  {sel && tool === "select" && (
                    <>
                      <circle cx={x1} cy={y1} r={6} fill="#fff" stroke="#2563eb" strokeWidth={2.5} style={{ cursor: "move" }}
                        onPointerDown={(e) => { e.stopPropagation(); pushHistory(customWalls); setDrag({ kind: "wall", wallId: w.id, end: "start" }); }} />
                      <circle cx={x2} cy={y2} r={6} fill="#fff" stroke="#2563eb" strokeWidth={2.5} style={{ cursor: "move" }}
                        onPointerDown={(e) => { e.stopPropagation(); pushHistory(customWalls); setDrag({ kind: "wall", wallId: w.id, end: "end" }); }} />
                    </>
                  )}
                </g>
              );
            })}

            {/* Live drawing preview */}
            {draft.length > 0 && (
              <g style={{ pointerEvents: "none" }}>
                {tool === "boundary" && draft.length >= 2 && (
                  <polygon points={toPtStr([...draft, cursor])} fill="#2563eb" fillOpacity={0.1} />
                )}
                <polyline points={toPtStr(draft)} fill="none" stroke="#2563eb" strokeWidth={3} strokeLinecap="round" strokeLinejoin="round" />
                {previewStart && (() => {
                  const [x1, y1] = worldToScreen(previewStart[0], previewStart[1]);
                  const [x2, y2] = worldToScreen(cursor[0], cursor[1]);
                  return (
                    <>
                      <line x1={x1} y1={y1} x2={x2} y2={y2} stroke={snapInfo.kind === "start" ? "#16a34a" : "#2563eb"} strokeWidth={2.5} strokeDasharray="6 4" />
                      <g transform={`translate(${(x1 + x2) / 2}, ${(y1 + y2) / 2 - 14})`}>
                        <rect x={-38} y={-11} width={76} height={20} rx={4} fill="#0f172a" />
                        <text textAnchor="middle" y={3} fontSize={10} fontWeight={600} fill="#fff">{fmtFt(previewLen)} · {previewAng}°</text>
                      </g>
                    </>
                  );
                })()}
                {draft.map((p, i) => {
                  const [px, py] = worldToScreen(p[0], p[1]);
                  return <circle key={i} cx={px} cy={py} r={i === 0 ? 7 : 4.5} fill={i === 0 ? "#16a34a" : "#2563eb"} stroke="#fff" strokeWidth={1.5} />;
                })}
              </g>
            )}

            {/* Measure tool */}
            {measurePts.length >= 1 && (() => {
              const a = measurePts[0], b = measurePts[1] || cursor;
              const [x1, y1] = worldToScreen(a[0], a[1]), [x2, y2] = worldToScreen(b[0], b[1]);
              const dM = dist(a, b);
              return (
                <g style={{ pointerEvents: "none" }}>
                  <line x1={x1} y1={y1} x2={x2} y2={y2} stroke="#ea580c" strokeWidth={2} strokeDasharray="5 3" />
                  <circle cx={x1} cy={y1} r={4} fill="#ea580c" /><circle cx={x2} cy={y2} r={4} fill="#ea580c" />
                  <rect x={(x1 + x2) / 2 - 52} y={(y1 + y2) / 2 - 22} width={104} height={20} rx={4} fill="#ea580c" />
                  <text x={(x1 + x2) / 2} y={(y1 + y2) / 2 - 8} textAnchor="middle" fontSize={10} fontWeight={700} fill="#fff">{fmtFt(dM)} ({dM.toFixed(2)} m)</text>
                </g>
              );
            })()}

            {/* Active snap indicator */}
            {snapInfo.kind !== "none" && (tool === "wall" || tool === "boundary" || tool === "measure" || !!drag) && (() => {
              const [sx, sy] = worldToScreen(snapInfo.pt[0], snapInfo.pt[1]);
              const col = snapInfo.kind === "start" || snapInfo.kind === "endpoint" ? "#16a34a" : "#2563eb";
              return <circle cx={sx} cy={sy} r={snapInfo.kind === "start" ? 11 : 6} fill="none" stroke={col} strokeWidth={2} style={{ pointerEvents: "none" }} />;
            })()}
          </svg>
        </div>

        {/* Right Side Inspector Panel */}
        <aside style={{ width: 290, background: "#fff", borderLeft: "1px solid #e2e8f0", padding: 14, overflowY: "auto", flexShrink: 0 }}>
          {showFloorProps && !selectedZone && !selectedWall ? (
            <div>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
                <b style={{ fontSize: 13 }}>Floor Properties</b>
                <button className="btn ghost sm" onClick={() => { setShowFloorProps(false); setEditFloorVerts(false); }}>✕</button>
              </div>
              <div style={{ background: "#f8fafc", border: "1px solid #e2e8f0", borderRadius: 6, padding: 8, fontSize: 12, marginBottom: 10 }}>
                <div><b>Shape:</b> {floorForm.shape || "rectangle"}</div>
                <div><b>Area:</b> {Math.round(polyAreaSqFt(currentFloorPts)).toLocaleString()} sq ft ({(polyAreaSqFt(currentFloorPts) / (M_TO_FT * M_TO_FT)).toFixed(1)} m²)</div>
              </div>
              <label style={{ fontSize: 11, color: "#64748b" }}>Shape preset</label>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 4, margin: "4px 0 8px" }}>
                {(["rectangle", "square", "l_shape", "t_shape"] as const).map((sh) => (
                  <button key={sh} className={"btn sm" + (floorForm.shape === sh ? " primary" : "")} onClick={() => applyFloorShapePreset(sh)}>
                    {sh === "l_shape" ? "L-Shape" : sh === "t_shape" ? "T-Shape" : sh.charAt(0).toUpperCase() + sh.slice(1)}
                  </button>
                ))}
              </div>
              <button className={"btn sm" + (editFloorVerts ? " primary" : "")} style={{ width: "100%", marginBottom: 8 }}
                onClick={() => setEditFloorVerts((v) => !v)}>
                {editFloorVerts ? "Done Editing Boundary" : "Edit Floor Boundary"}
              </button>
              <div style={{ display: "flex", gap: 6, marginBottom: 8 }}>
                <div style={{ flex: 1 }}>
                  <label style={{ fontSize: 11, color: "#64748b" }}>Width ({floorForm.unit === "ft" ? "ft" : "m"})</label>
                  <input className="input" type="number" step="0.5" style={{ width: "100%" }}
                    value={floorForm.unit === "ft" ? Number((Number(floorForm.width || 20) * M_TO_FT).toFixed(1)) : Number(floorForm.width || 20)}
                    onChange={(e) => { const v = Number(e.target.value); setFloorForm({ ...floorForm, width: floorForm.unit === "ft" ? v * FT_TO_M : v, points: null }); }} />
                </div>
                <div style={{ flex: 1 }}>
                  <label style={{ fontSize: 11, color: "#64748b" }}>Length ({floorForm.unit === "ft" ? "ft" : "m"})</label>
                  <input className="input" type="number" step="0.5" style={{ width: "100%" }}
                    value={floorForm.unit === "ft" ? Number((Number(floorForm.length || 15) * M_TO_FT).toFixed(1)) : Number(floorForm.length || 15)}
                    onChange={(e) => { const v = Number(e.target.value); setFloorForm({ ...floorForm, length: floorForm.unit === "ft" ? v * FT_TO_M : v, points: null }); }} />
                </div>
              </div>
              <div style={{ display: "flex", gap: 6, marginBottom: 8 }}>
                <div style={{ flex: 1 }}>
                  <label style={{ fontSize: 11, color: "#64748b" }}>Thickness (m)</label>
                  <input className="input" type="number" step="0.02" min="0.02" max="2" style={{ width: "100%" }}
                    value={floorForm.thickness ?? 0.15} onChange={(e) => setFloorForm({ ...floorForm, thickness: e.target.value })} />
                </div>
                <div style={{ flex: 1 }}>
                  <label style={{ fontSize: 11, color: "#64748b" }}>Elevation (m)</label>
                  <input className="input" type="number" step="0.05" min="-2" max="10" style={{ width: "100%" }}
                    value={floorForm.elevation ?? 0} onChange={(e) => setFloorForm({ ...floorForm, elevation: e.target.value })} />
                </div>
              </div>
              <label style={{ fontSize: 11, color: "#64748b" }}>Unit</label>
              <select className="input" style={{ width: "100%", marginBottom: 8 }} value={floorForm.unit || "ft"}
                onChange={(e) => setFloorForm({ ...floorForm, unit: e.target.value })}>
                <option value="ft">Feet (ft)</option>
                <option value="m">Metres (m)</option>
              </select>
              <label style={{ display: "flex", justifyContent: "space-between", fontSize: 12, marginBottom: 6 }}>
                <span>Floor colour</span>
                <input type="color" value={floorForm.floor_color || "#d9e0e8"} onChange={(e) => setFloorForm({ ...floorForm, floor_color: e.target.value })} />
              </label>
              <label style={{ fontSize: 11, color: "#64748b" }}>Material finish</label>
              <select className="input" style={{ width: "100%", marginBottom: 8 }} value={floorForm.material || "matte"}
                onChange={(e) => setFloorForm({ ...floorForm, material: e.target.value })}>
                {["matte", "glossy", "metallic", "concrete", "epoxy"].map((m) => <option key={m} value={m}>{m}</option>)}
              </select>
              <label style={{ fontSize: 11, color: "#64748b" }}>Opacity ({Math.round(Number(floorForm.opacity ?? 1) * 100)}%)</label>
              <input type="range" min="0.2" max="1" step="0.05" style={{ width: "100%", marginBottom: 10 }}
                value={floorForm.opacity ?? 1} onChange={(e) => setFloorForm({ ...floorForm, opacity: Number(e.target.value) })} />
              <button className="btn sm primary" style={{ width: "100%" }} disabled={busy} onClick={saveFloorConfig}>Save Floor</button>
            </div>
          ) : selectedZone ? (
            <div>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
                <b style={{ fontSize: 13 }}>Zone Settings</b>
                <span style={{ fontSize: 11, color: "#2563eb", background: "#eff6ff", padding: "2px 6px", borderRadius: 4 }}>{selectedZone.id}</span>
              </div>
              <div style={{ background: "#f8fafc", border: "1px solid #e2e8f0", borderRadius: 6, padding: 8, fontSize: 12, marginBottom: 10 }}>
                <div><b>Area:</b> {selectedZone.metrics?.area_sqft?.toLocaleString()} sq ft</div>
                <div><b>Bounds:</b> {selectedZone.metrics?.width_ft} × {selectedZone.metrics?.length_ft} ft</div>
                <div><b>Tiles ({selectedZone.tile_w_ft}×{selectedZone.tile_l_ft} ft):</b> <b style={{ color: "#1d4ed8" }}>{selectedZone.metrics?.total_tiles}</b> ({selectedZone.metrics?.full_tiles} full, {selectedZone.metrics?.partial_tiles} partial)</div>
              </div>
              <label style={{ fontSize: 11, color: "#64748b" }}>Zone name</label>
              <input className="input" style={{ width: "100%", marginBottom: 8 }} value={zForm.name || ""} onChange={(e) => setZForm({ ...zForm, name: e.target.value })} />
              <div style={{ display: "flex", gap: 6, marginBottom: 8 }}>
                <div style={{ flex: 1 }}>
                  <label style={{ fontSize: 11, color: "#64748b" }}>Width (ft)</label>
                  <input className="input" type="number" step="0.5" style={{ width: "100%" }} value={zForm.width_ft ?? ""} onChange={(e) => setZForm({ ...zForm, width_ft: e.target.value })} />
                </div>
                <div style={{ flex: 1 }}>
                  <label style={{ fontSize: 11, color: "#64748b" }}>Length (ft)</label>
                  <input className="input" type="number" step="0.5" style={{ width: "100%" }} value={zForm.length_ft ?? ""} onChange={(e) => setZForm({ ...zForm, length_ft: e.target.value })} />
                </div>
              </div>
              <label style={{ fontSize: 11, color: "#64748b" }}>Tile size presets</label>
              <div style={{ display: "flex", gap: 4, margin: "4px 0 8px" }}>
                {[1, 2, 3, 4].map((sz) => (
                  <button key={sz} className={"btn sm" + (Number(zForm.tile_w_ft) === sz && Number(zForm.tile_l_ft) === sz ? " primary" : "")}
                    onClick={() => { setZForm({ ...zForm, tile_w_ft: sz, tile_l_ft: sz }); saveZonePatch({ tile_w_ft: sz, tile_l_ft: sz }); }}>
                    {sz}×{sz} ft
                  </button>
                ))}
              </div>
              <div style={{ display: "flex", gap: 6, marginBottom: 8 }}>
                <div style={{ flex: 1 }}>
                  <label style={{ fontSize: 11, color: "#64748b" }}>Tile W (ft)</label>
                  <input className="input" type="number" step="0.25" style={{ width: "100%" }} value={zForm.tile_w_ft ?? 1} onChange={(e) => setZForm({ ...zForm, tile_w_ft: e.target.value })} />
                </div>
                <div style={{ flex: 1 }}>
                  <label style={{ fontSize: 11, color: "#64748b" }}>Tile L (ft)</label>
                  <input className="input" type="number" step="0.25" style={{ width: "100%" }} value={zForm.tile_l_ft ?? 1} onChange={(e) => setZForm({ ...zForm, tile_l_ft: e.target.value })} />
                </div>
              </div>
              <label style={{ display: "flex", justifyContent: "space-between", fontSize: 12, marginBottom: 6 }}>
                <span><input type="checkbox" checked={!!zForm.grid_visible} onChange={(e) => setZForm({ ...zForm, grid_visible: e.target.checked })} /> Show tile grid</span>
                <input type="color" value={zForm.grid_color || "#2563eb"} onChange={(e) => setZForm({ ...zForm, grid_color: e.target.value })} />
              </label>
              <label style={{ display: "flex", justifyContent: "space-between", fontSize: 12, marginBottom: 6 }}>
                <span><input type="checkbox" checked={!!zForm.wall_visible} onChange={(e) => setZForm({ ...zForm, wall_visible: e.target.checked })} /> Show walls</span>
                <input type="color" value={zForm.wall_color || "#475569"} onChange={(e) => setZForm({ ...zForm, wall_color: e.target.value })} />
              </label>
              <div style={{ display: "flex", gap: 6, marginBottom: 10 }}>
                <div style={{ flex: 1 }}>
                  <label style={{ fontSize: 11, color: "#64748b" }}>Wall H (m)</label>
                  <input className="input" type="number" step="0.1" style={{ width: "100%" }} value={zForm.wall_height ?? 0.9} onChange={(e) => setZForm({ ...zForm, wall_height: e.target.value })} />
                </div>
                <div style={{ flex: 1 }}>
                  <label style={{ fontSize: 11, color: "#64748b" }}>Wall T (m)</label>
                  <input className="input" type="number" step="0.01" style={{ width: "100%" }} value={zForm.wall_thickness ?? 0.08} onChange={(e) => setZForm({ ...zForm, wall_thickness: e.target.value })} />
                </div>
              </div>
              <div style={{ display: "flex", gap: 6 }}>
                <button className="btn sm primary" style={{ flex: 1 }} disabled={busy} onClick={() => saveZonePatch({
                  name: zForm.name, width_ft: Number(zForm.width_ft), length_ft: Number(zForm.length_ft),
                  tile_w_ft: Number(zForm.tile_w_ft), tile_l_ft: Number(zForm.tile_l_ft),
                  grid_visible: !!zForm.grid_visible, grid_color: zForm.grid_color, fill_color: zForm.fill_color,
                  wall_visible: !!zForm.wall_visible, wall_height: Number(zForm.wall_height), wall_thickness: Number(zForm.wall_thickness), wall_color: zForm.wall_color,
                })}>Apply</button>
                <button className="btn sm" style={{ color: "#b91c1c" }} disabled={busy} onClick={deleteSelected}>Delete</button>
              </div>
            </div>
          ) : selectedWall ? (
            <div>
              <b style={{ fontSize: 13 }}>Wall Settings</b>
              <div style={{ fontSize: 12, color: "#475569", margin: "8px 0" }}>
                Length: <b>{fmtFt(dist(selectedWall.start, selectedWall.end))}</b>
              </div>
              <label style={{ fontSize: 11, color: "#64748b" }}>Exact length (ft)</label>
              <div style={{ display: "flex", gap: 6, marginBottom: 8 }}>
                <input className="input" type="number" step="0.5" defaultValue={(dist(selectedWall.start, selectedWall.end) * M_TO_FT).toFixed(1)} id="wallLenInput" style={{ flex: 1 }} />
                <button className="btn sm primary" onClick={() => updateWallLength(Number((document.getElementById("wallLenInput") as HTMLInputElement).value))}>Set</button>
              </div>
              <label style={{ fontSize: 11, color: "#64748b" }}>Thickness (m)</label>
              <input className="input" type="number" step="0.01" style={{ width: "100%", marginBottom: 8 }} value={selectedWall.thickness}
                onChange={(e) => persistWalls(customWalls.map((w) => (w.id === selectedWall.id ? { ...w, thickness: Number(e.target.value) || 0.08 } : w)))} />
              <label style={{ fontSize: 11, color: "#64748b" }}>Height (m)</label>
              <input className="input" type="number" step="0.1" style={{ width: "100%", marginBottom: 10 }} value={selectedWall.height}
                onChange={(e) => persistWalls(customWalls.map((w) => (w.id === selectedWall.id ? { ...w, height: Number(e.target.value) || 0.9 } : w)))} />
              <button className="btn sm" style={{ width: "100%", color: "#b91c1c" }} onClick={deleteSelected}>Delete Wall</button>
              <p style={{ fontSize: 11, color: "#64748b", marginTop: 8 }}>Tip: drag either blue endpoint handle directly on the canvas to adjust this wall.</p>
            </div>
          ) : (
            <div>
              <b style={{ fontSize: 13 }}>Zones ({zones.length})</b>
              {zones.length === 0 && <p style={{ fontSize: 12, color: "#64748b" }}>No zones yet. Select <b>Draw Wall</b> or <b>Draw Boundary</b> and click points on the floor.</p>}
              <div style={{ marginTop: 6, display: "flex", flexDirection: "column", gap: 4 }}>
                {zones.map((z) => (
                  <button key={z.id} onClick={() => { setSelectedZoneId(z.id); setSelectedWallId(null); setTool("select"); }}
                    style={{ textAlign: "left", padding: "7px 9px", borderRadius: 6, border: "1px solid #e2e8f0", background: "#f8fafc", cursor: "pointer", fontSize: 12 }}>
                    <b>{z.name}</b>
                    <div style={{ fontSize: 11, color: "#64748b" }}>{z.metrics?.area_sqft} sq ft · {z.metrics?.total_tiles} tiles</div>
                  </button>
                ))}
              </div>
              <div style={{ borderTop: "1px solid #e2e8f0", marginTop: 14, paddingTop: 10, fontSize: 11, color: "#64748b", lineHeight: 1.5 }}>
                <b>Quick tips</b>
                <div>• Scroll wheel zooms toward cursor</div>
                <div>• Middle/right-drag pans the floor</div>
                <div>• Hold <b>Shift</b> for 0°/90° walls</div>
                <div>• Type a number while drawing + <b>Enter</b> for exact length (ft)</div>
                <div>• Click the green start dot to close a zone automatically</div>
              </div>
            </div>
          )}
        </aside>
      </div>

      {deletePrompt && (
        <div style={{ position: "fixed", inset: 0, background: "rgba(15,23,42,0.45)", zIndex: 120, display: "grid", placeItems: "center", padding: 16 }} role="dialog" aria-modal="true" aria-label="Delete zone warning">
          <div className="card" style={{ width: "min(440px, 100%)", padding: 18, boxShadow: "0 12px 32px rgba(0,0,0,0.2)" }}>
            <h3 style={{ margin: "0 0 8px", color: "#b91c1c" }}>Delete zone “{deletePrompt.zone.name}”?</h3>
            <p className="small" style={{ margin: "0 0 10px" }}>
              This zone has <b>{deletePrompt.racs.length}</b> associated RAC(s):{" "}
              <b>{deletePrompt.racs.map((r) => r.name || r.id).join(", ")}</b>.
              Deleting the zone will <b>not</b> delete any RAC worksheets, machines, or relationships.
            </p>
            <label className="small" style={{ display: "block", marginBottom: 14 }}>
              Reassign associated RAC(s) to:
              <select
                value={deletePrompt.reassignTo}
                onChange={(e) => setDeletePrompt({ ...deletePrompt, reassignTo: e.target.value })}
                style={{ width: "100%", marginTop: 4, padding: "6px 8px", borderRadius: 6, border: "1px solid #cbd5e1" }}
              >
                <option value="">Leave unassigned (no zone)</option>
                {zones.filter((x) => x.id !== deletePrompt.zone.id).map((x) => (
                  <option key={x.id} value={x.id}>{x.name}</option>
                ))}
              </select>
            </label>
            <div className="row" style={{ justifyContent: "flex-end", gap: 8 }}>
              <button className="btn sm" disabled={busy} onClick={() => setDeletePrompt(null)}>Cancel</button>
              <button className="btn sm danger" disabled={busy} onClick={confirmDeleteZone}>
                {deletePrompt.reassignTo ? "Reassign & Delete Zone" : "Detach & Delete Zone"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Status Bar */}
      <footer style={{ height: 34, background: "#fff", borderTop: "1px solid #e2e8f0", display: "flex", alignItems: "center", gap: 14, padding: "0 12px", fontSize: 12, color: "#475569", flexShrink: 0 }}>
        <span>Cursor: <b>{(cursor[0] * M_TO_FT).toFixed(1)} ft, {(cursor[1] * M_TO_FT).toFixed(1)} ft</b></span>
        <span>Snap: <b>{snapInfo.kind === "none" ? "free" : snapInfo.kind}</b></span>
        {(tool === "wall" || tool === "boundary") && draft.length > 0 && (
          <form onSubmit={(e) => { e.preventDefault(); commitExactLength(); }} style={{ display: "flex", alignItems: "center", gap: 4 }}>
            <label>Exact length (ft):</label>
            <input value={exactLen} onChange={(e) => setExactLen(e.target.value)} placeholder="e.g. 20"
              style={{ width: 64, padding: "2px 6px", border: "1px solid #cbd5e1", borderRadius: 4, fontSize: 12 }} />
            <button type="submit" className="btn sm">Set</button>
          </form>
        )}
        <span style={{ flex: 1, textAlign: "right", color: "#64748b" }}>
          {statusMsg || (tool === "wall" ? "Click to place wall points · click green start dot or press Enter to finish" : tool === "boundary" ? "Click zone corners · click green start dot to create zone" : tool === "measure" ? "Click two points to measure distance" : "Click a zone or wall to edit · drag blue handles to reshape")}
        </span>
      </footer>
    </div>
  );
}
