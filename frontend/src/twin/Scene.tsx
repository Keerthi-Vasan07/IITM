import { useEffect, useMemo, useRef } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Environment, Html, Lightformer, OrbitControls } from "@react-three/drei";
import * as THREE from "three";
import { api } from "../api.js";
import { useTwin } from "./store";
import { rig, stopCamera } from "./camera";
import { openRack, selectMachine } from "./actions";
import {
  BASE, MACH_D, PDU_DIM, RACK_D, RACK_W, UH, boxesOverlap, cablePoints, checkGridPlacement, floorBounds, machineBox, pduSlot, rackHeight,
} from "./geometry";

const BLUE = "#2f6fed", AMBER = "#e8890c";
let _rackTooltip: ((name: string | null, clientX: number, clientY: number) => void) | null = null;

function Bridge({ active, maxDist }: { active: boolean; maxDist: number }) {
  const { camera, controls, invalidate } = useThree() as any;
  const { scene } = useThree() as any;
  useEffect(() => { rig.camera = camera; rig.controls = controls; (rig as any).scene = scene; }, [camera, controls, scene]);
  useEffect(() => {
    if (!camera) return;
    const neededFar = Math.max(2000, maxDist * 6);
    if (camera.far !== neededFar) {
      camera.far = neededFar;
      camera.updateProjectionMatrix();
    }
  }, [camera, maxDist]);
  useEffect(() => { if (active) invalidate(); }, [active, invalidate]);
  useEffect(() => {
    if (!controls) return;
    const stop = () => stopCamera();              // the user took over: cancel any running camera move
    controls.addEventListener("start", stop);
    return () => controls.removeEventListener("start", stop);
  }, [controls]);
  return null;
}

const Mat = ({ c, m = 0.6, r = 0.4, o = 1, e, ei = 0 }: any) =>
  <meshStandardMaterial color={c} metalness={m} roughness={r} transparent={o < 1} opacity={o} emissive={e || "#000"} emissiveIntensity={ei} />;
const Box = ({ p, s, c, m, r, o, shadow = true, ...rest }: any) =>
  <mesh position={p} castShadow={shadow} receiveShadow {...rest}><boxGeometry args={s} /><Mat c={c} m={m} r={r} o={o} /></mesh>;

// ------------------------------------------------------------------ machine
function MachineMesh({ m, rackInspected }: { m: any; rackInspected: boolean }) {
  const sel = useTwin((s: any) => s.machineId === m.id);
  const hover = useTwin((s: any) => s.hoverId === m.id);
  const hl = useTwin((s: any) => s.highlight.machineIds.includes(m.id));
  const mode = useTwin((s: any) => s.mode);
  const glow = sel ? 0.75 : hover ? 0.4 : hl ? 0.3 : 0;
  return (
    <>
      {m.segments.map(([lo, hi]: number[], i: number) => {
        const b = machineBox(lo, hi), [w, h, d] = b.size, f = d / 2 + 0.005;
        const vents = Math.max(4, Math.min(14, Math.round(w * 26)));
        return (
          <group key={i} position={b.center} name={`machine:${m.id}`} userData={{ entityId: m.id }}
            onClick={(e: any) => { if (rackInspected && mode === "explore") { e.stopPropagation(); selectMachine(m.id, { fly: true, keepEntity: true }); } }}
            onPointerOver={(e: any) => { if (rackInspected) { e.stopPropagation(); useTwin.setState({ hoverId: m.id }); document.body.style.cursor = "pointer"; } }}
            onPointerOut={() => { useTwin.setState({ hoverId: null }); document.body.style.cursor = ""; }}>
            <mesh castShadow receiveShadow><boxGeometry args={b.size} /><Mat c="#3b4048" m={0.7} r={0.35} e={BLUE} ei={glow} /></mesh>
            <Box p={[0, 0, f]} s={[w, h, 0.01]} c="#9aa2ab" m={0.9} r={0.3} shadow={false} />
            <Box p={[-w / 2 - 0.012, 0, f]} s={[0.03, h * 0.9, 0.02]} c="#1b1b1d" shadow={false} />
            <Box p={[w / 2 + 0.012, 0, f]} s={[0.03, h * 0.9, 0.02]} c="#1b1b1d" shadow={false} />
            {Array.from({ length: vents }, (_, k) =>
              <Box key={k} p={[-w * 0.3 + (k * w * 0.62) / vents, 0, f + 0.007]} s={[w * 0.035, h * 0.55, 0.006]} c="#15171a" m={0.2} r={0.8} shadow={false} />)}
            <mesh position={[w * 0.38, h * 0.25, f + 0.008]}><boxGeometry args={[0.008, 0.008, 0.004]} /><meshBasicMaterial color="#3ddc84" /></mesh>
            {i === 0 && (rackInspected || sel) &&
              <Html position={[-w / 2 - 0.09, 0, f]} center className={"mtag" + (sel ? " sel" : "")} zIndexRange={[5, 0]}>{m.number}</Html>}
          </group>
        );
      })}
    </>
  );
}

// ------------------------------------------------------------------ vertical PDU strip
function PduStrip({ pdu, slot, inspected }: { pdu: any; slot: any; inspected: boolean }) {
  const hl = useTwin((s: any) => s.highlight.pduIds.includes(pdu.id));
  const hover = useTwin((s: any) => s.hoverId === pdu.id);
  const [w, h, d] = slot.box.size;
  const allCables = useTwin((s: any) => s.scene.cables);
  const connected = useMemo(() => allCables.filter((c: any) => c.pdu_id === pdu.id), [allCables, pdu.id]);
  const outlets = 18;
  const side = slot.side;                          // outlets face the machines (inner face)
  return (
    <group position={slot.box.center} name={`pdu:${pdu.id}`} userData={{ entityId: pdu.id }}
      onClick={(e: any) => { if (inspected) { e.stopPropagation(); import("./actions").then((a) => a.focusEntity(pdu.id)); } }}
      onPointerOver={(e: any) => { if (inspected) { e.stopPropagation(); useTwin.setState({ hoverId: pdu.id }); document.body.style.cursor = "pointer"; } }}
      onPointerOut={() => { useTwin.setState({ hoverId: null }); document.body.style.cursor = ""; }}>
      <mesh castShadow receiveShadow><boxGeometry args={[w, h, d]} /><Mat c="#d7dbe0" m={0.5} r={0.45} e={BLUE} ei={hl ? 0.55 : hover ? 0.3 : 0} /></mesh>
      <Box p={[0, h / 2 - 0.05, 0]} s={[w + 0.004, 0.1, d + 0.004]} c="#2a2d33" shadow={false} />
      {Array.from({ length: outlets }, (_, i) => {   // decorative outlet modules (the dataset does not record socket counts)
        const y = -h / 2 + 0.12 + (i * (h - 0.3)) / (outlets - 1);
        return <Box key={i} p={[-side * (w / 2 - 0.002), y, 0]} s={[0.006, 0.03, d * 0.6]} c="#16181b" m={0.1} r={0.9} shadow={false} />;
      })}
      {connected.map((c: any) => {                  // lit plug marker at each recorded connection
        const m = useTwin.getState().machineById(c.machine_id);
        if (!m) return null;
        const b = machineBox(m.segments[0][0], m.segments[m.segments.length - 1][1]);
        const y = Math.min(h / 2 - 0.05, Math.max(-h / 2 + 0.05, b.center[1] - slot.box.center[1]));
        return <mesh key={c.id} position={[-side * (w / 2 + 0.004), y, 0]}><boxGeometry args={[0.008, 0.016, 0.014]} /><meshBasicMaterial color={c.branch === 1 ? BLUE : AMBER} /></mesh>;
      })}
      {(inspected || hl) && <Html position={[0, h / 2 + 0.07, 0]} center className={"ptag" + (hl ? " sel" : "")} zIndexRange={[5, 0]}>{pdu.name}</Html>}
    </group>
  );
}

// ------------------------------------------------------------------ animated machine -> PDU cable
function Cable({ cable, mbox, slot, branch, dim, active }: any) {
  const sig = `${cable.id}|${slot.index}|${mbox.center[1].toFixed(4)}|${mbox.size[1].toFixed(4)}`;   // stable key: geometry is rebuilt (and re-animated) only when the connection really changes
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const curve = useMemo(() => new THREE.CatmullRomCurve3(cablePoints(mbox, slot, branch).map((p) => new THREE.Vector3(...p)), false, "catmullrom", 0.5), [sig]);
  const geo = useMemo(() => new THREE.TubeGeometry(curve, 28, 0.0075, 8, false), [curve]);
  const total = geo.index!.count;
  const prog = useRef(0), dot = useRef<THREE.Mesh>(null!), clock = useRef(0);
  useFrame((_, dt) => {
    if (prog.current < 1) {                         // "plug in": the cable grows from the machine to the PDU
      prog.current = Math.min(1, prog.current + dt / 0.75);
      const e = prog.current * prog.current * (3 - 2 * prog.current);
      geo.setDrawRange(0, Math.floor((total * e) / 6) * 6);
    }
    if (active && dot.current) {                   // marker travelling along a highlighted recorded connection (visual only)
      clock.current = (clock.current + dt * 0.55) % 1;
      dot.current.position.copy(curve.getPoint(clock.current));
    }
  });
  useEffect(() => { prog.current = 0; geo.setDrawRange(0, 0); }, [geo]);
  const color = branch === 1 ? BLUE : AMBER;
  return (
    <group name={cable.id} userData={{ entityId: cable.machine_id, pduId: cable.pdu_id }}>
      <mesh geometry={geo}><meshStandardMaterial color={color} roughness={0.5} metalness={0.1} transparent opacity={dim ? 0.28 : 1} emissive={color} emissiveIntensity={active ? 0.5 : 0.08} /></mesh>
      {active && <mesh ref={dot}><sphereGeometry args={[0.016, 12, 12]} /><meshBasicMaterial color="#ffffff" /></mesh>}
    </group>
  );
}

// ------------------------------------------------------------------ rack
function Rack({ rack }: { rack: any }) {
  const scene = useTwin((s: any) => s.scene);
  const inspect = useTwin((s: any) => s.inspectRack === rack.id);
  const hl = useTwin((s: any) => s.highlight.rackIds.includes(rack.id));
  const mode = useTwin((s: any) => s.mode);
  const carry = useTwin((s: any) => s.carry);
  const dragRef = useRef<{ sx: number; sy: number; active: boolean } | null>(null);
  const showCables = useTwin((s: any) => s.showCables);
  const highlight = useTwin((s: any) => s.highlight);
  const door = useRef<THREE.Mesh>(null!), sides = useRef<THREE.Group>(null!);
  const L = rack.layout, h = rackHeight(rack.total_u);
  const machines = scene.machines.filter((m: any) => m.rac_id === rack.id && m.placed);
  const pdus = rack.pdu_ids.map((id: string, i: number) => ({ pdu: scene.pdus.find((p: any) => p.id === id), slot: pduSlot(i) }));
  const drawnPdu = new Map<string, any>(pdus.filter((x: any) => x.slot).map((x: any) => [x.pdu.id, x.slot]));
  const machineBoxById = useMemo(() => new Map(machines.map((m: any) => [m.id, machineBox(m.segments[0][0], m.segments[m.segments.length - 1][1])])), [machines]);
  const cables = scene.cables.filter((c: any) => (scene.machines.find((m: any) => m.id === c.machine_id)?.rac_id === rack.id) && drawnPdu.has(c.pdu_id) && !c.cross_rack);
  const anyHl = highlight.machineIds.length || highlight.pduIds.length;

  useFrame((_, dt) => {                            // open / close the front door smoothly
    const target = inspect ? 0 : 0.94;
    const mat = door.current?.material as THREE.MeshStandardMaterial;
    if (mat) {
      mat.opacity += (target - mat.opacity) * Math.min(1, dt * 7);
      door.current.visible = mat.opacity > 0.03;
    }
  });

  return (
    <group
      position={[L.x, Number(L.position_y ?? 0), L.z]}
      rotation={[
        (Number(L.rotation_x ?? 0) * Math.PI) / 180,
        (L.rotation * Math.PI) / 180,
        (Number(L.rotation_z ?? 0) * Math.PI) / 180,
      ]}
      scale={[Number(L.scale_x ?? 1), Number(L.scale_y ?? 1), Number(L.scale_z ?? 1)]}
      name={`rack:${rack.id}`}
      userData={{ entityId: rack.id }}
      onPointerDown={(e: any) => {
        if (inspect || carry) return;
        dragRef.current = { sx: e.clientX, sy: e.clientY, active: false };
      }}
      onPointerOver={(e: any) => {
        e.stopPropagation();
        if (!carry) _rackTooltip?.(rack.name, e.clientX, e.clientY);
      }}
      onPointerOut={(e: any) => {
        e.stopPropagation();
        _rackTooltip?.(null, 0, 0);
      }}
      onClick={(e: any) => {
        if (carry) return;
        if (dragRef.current?.active) { dragRef.current = null; return; }
        dragRef.current = null;
        if (mode === "build") { e.stopPropagation(); useTwin.setState({ carry: { id: rack.id, rotation: L.rotation } }); }
        else if (!inspect) { e.stopPropagation(); openRack(rack.id); }
      }}
      onPointerMove={(e: any) => {
        if (carry) { _rackTooltip?.(null, 0, 0); e.stopPropagation(); useTwin.setState({ cursor: [e.point.x, e.point.z] }); return; }
        e.stopPropagation();
        _rackTooltip?.(rack.name, e.clientX, e.clientY);
        if (dragRef.current && !dragRef.current.active && (e.buttons & 1)) {
          if (Math.hypot(e.clientX - dragRef.current.sx, e.clientY - dragRef.current.sy) > 6) {
            dragRef.current.active = true;
            _rackTooltip?.(null, 0, 0);
            if ((rig as any).controls) (rig as any).controls.enabled = false;
            useTwin.setState({ carry: { id: rack.id, rotation: L.rotation }, cursor: [e.point.x, e.point.z] });
          }
        }
      }}>
      {[[-1, -1], [1, -1], [-1, 1], [1, 1]].map(([a, b], i) =>
        <Box key={i} p={[a * (RACK_W / 2 - 0.015), h / 2, b * (RACK_D / 2 - 0.015)]} s={[0.03, h, 0.03]} c="#17191c" m={0.8} />)}
      <Box p={[0, h - 0.01, 0]} s={[RACK_W, 0.02, RACK_D]} c="#202328" />
      <Box p={[0, 0.04, 0]} s={[RACK_W, 0.06, RACK_D]} c="#202328" />
      {!inspect && <Box p={[0, h / 2, -RACK_D / 2 + 0.004]} s={[RACK_W, h, 0.008]} c="#1f2226" />}   {/* rear panel is removed while the rack is open so PDUs and cables can be seen */}
      <group ref={sides}>
        {[-1, 1].map((s) => <Box key={s} p={[s * (RACK_W / 2 - 0.004), h / 2, 0]} s={[0.008, h, RACK_D]} c="#26292e" o={inspect ? 0.12 : 0.95} shadow={!inspect} />)}
      </group>
      {[-1, 1].map((s) => <Box key={s} p={[s * 0.255, h / 2, RACK_D / 2 - 0.03]} s={[0.02, h - 0.1, 0.01]} c="#8b9096" m={0.9} />)}

      {machines.map((m: any) => <MachineMesh key={m.id} m={m} rackInspected={inspect} />)}
      {pdus.map(({ pdu, slot }: any) => slot && <PduStrip key={pdu.id} pdu={pdu} slot={slot} inspected={inspect} />)}

      {(inspect && showCables || (anyHl && hl && showCables)) && cables.map((c: any) => {
        const slot = drawnPdu.get(c.pdu_id), mb = machineBoxById.get(c.machine_id);
        if (!slot || !mb) return null;
        const active = highlight.machineIds.includes(c.machine_id) && (highlight.source === "machine" || highlight.pduIds.includes(c.pdu_id) || highlight.source === "PDU");
        const sel = highlight.source === "machine" ? highlight.machineIds.includes(c.machine_id) : highlight.source === "PDU" ? highlight.pduIds.includes(c.pdu_id) : true;
        return <Cable key={c.id} cable={c} branch={c.branch} mbox={mb} slot={slot} dim={!!anyHl && !sel} active={sel && !!anyHl && active} />;
      })}

      <mesh ref={door} position={[0, h / 2, RACK_D / 2 + 0.01]} castShadow>
        <boxGeometry args={[RACK_W - 0.02, h - 0.1, 0.02]} />
        <meshStandardMaterial color={hl ? BLUE : "#0f1114"} metalness={0.9} roughness={0.25} transparent opacity={0.94} />
      </mesh>
      {inspect && Array.from({ length: rack.total_u }, (_, i) => (i + 1) % 2 === 1 || i + 1 === rack.total_u
        ? <Html key={i} position={[-0.34, BASE + (i + 0.5) * UH, RACK_D / 2]} center className="ulabel" zIndexRange={[4, 0]}>{i + 1}</Html> : null)}
      {(hl || inspect) && <Html position={[0, h + 0.25, 0]} center className="rtag" zIndexRange={[5, 0]}>{rack.name}</Html>}
    </group>
  );
}

// ------------------------------------------------------------------ interactive floor zones
const FEET_TO_M = 0.6096;

/** Compute clipped horizontal/vertical grid line segments strictly inside a 2D polygon (x, z). */
function clippedGridSegments(pts: [number, number][], tileW_m: number, tileL_m: number): number[] {
  if (!pts || pts.length < 3 || tileW_m <= 0.05 || tileL_m <= 0.05) return [];
  const xs = pts.map((p) => p[0]);
  const zs = pts.map((p) => p[1]);
  const minX = Math.min(...xs), maxX = Math.max(...xs);
  const minZ = Math.min(...zs), maxZ = Math.max(...zs);
  const verts: number[] = [];
  const y = 0.022;
  const maxLines = 250;

  // Constant-Z horizontal scanlines clipped to polygon
  const nZ = Math.min(maxLines, Math.floor((maxZ - minZ) / tileL_m) + 1);
  for (let i = 0; i <= nZ; i++) {
    const z = minZ + i * tileL_m;
    if (z > maxZ + 1e-4) break;
    const hits: number[] = [];
    for (let j = 0; j < pts.length; j++) {
      const [x1, z1] = pts[j];
      const [x2, z2] = pts[(j + 1) % pts.length];
      if ((z1 <= z && z2 > z) || (z2 <= z && z1 > z)) {
        hits.push(x1 + ((z - z1) / (z2 - z1)) * (x2 - x1));
      }
    }
    hits.sort((a, b) => a - b);
    for (let k = 0; k + 1 < hits.length; k += 2) {
      verts.push(hits[k], y, z, hits[k + 1], y, z);
    }
  }

  // Constant-X vertical scanlines clipped to polygon
  const nX = Math.min(maxLines, Math.floor((maxX - minX) / tileW_m) + 1);
  for (let i = 0; i <= nX; i++) {
    const x = minX + i * tileW_m;
    if (x > maxX + 1e-4) break;
    const hits: number[] = [];
    for (let j = 0; j < pts.length; j++) {
      const [x1, z1] = pts[j];
      const [x2, z2] = pts[(j + 1) % pts.length];
      if ((x1 <= x && x2 > x) || (x2 <= x && x1 > x)) {
        hits.push(z1 + ((x - x1) / (x2 - x1)) * (z2 - z1));
      }
    }
    hits.sort((a, b) => a - b);
    for (let k = 0; k + 1 < hits.length; k += 2) {
      verts.push(x, y, hits[k], x, y, hits[k + 1]);
    }
  }
  return verts;
}

function ZoneFloor({ zone, onPlace }: { zone: any; onPlace?: () => void }) {
  const selected = useTwin((s: any) => s.selectedZoneId === zone.id);
  const drawing = useTwin((s: any) => s.drawing);
  const carry = useTwin((s: any) => s.carry);
  const pts: [number, number][] = zone.points || [];

  const shapeGeo = useMemo(() => {
    if (pts.length < 3) return null;
    const sh = new THREE.Shape();
    sh.moveTo(pts[0][0], -pts[0][1]);
    for (let i = 1; i < pts.length; i++) sh.lineTo(pts[i][0], -pts[i][1]);
    sh.closePath();
    const g = new THREE.ShapeGeometry(sh);
    g.rotateX(-Math.PI / 2);
    return g;
  }, [JSON.stringify(pts)]); // eslint-disable-line

  const gridGeo = useMemo(() => {
    if (!zone.grid_visible) return null;
    const tw = Number(zone.tile_w_ft || 1) * FEET_TO_M;
    const tl = Number(zone.tile_l_ft || 1) * FEET_TO_M;
    const arr = clippedGridSegments(pts, tw, tl);
    if (!arr.length) return null;
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(arr, 3));
    return g;
  }, [JSON.stringify(pts), zone.tile_w_ft, zone.tile_l_ft, zone.grid_visible]); // eslint-disable-line

  if (!shapeGeo) return null;
  const cx = zone.centroid?.[0] ?? 0;
  const cz = zone.centroid?.[1] ?? 0;
  return (
    <group name={`zone:${zone.id}`}>
      <mesh
        geometry={shapeGeo}
        position={[0, 0.015, 0]}
        onPointerMove={(e: any) => {
          if (carry) {
            e.stopPropagation();
            useTwin.setState({ cursor: [e.point.x, e.point.z] });
          }
        }}
        onPointerUp={(e: any) => {
          if (carry && onPlace) {
            e.stopPropagation();
            onPlace();
          }
        }}
        onClick={(e: any) => {
          if (drawing) return;
          if (carry && onPlace) {
            e.stopPropagation();
            onPlace();
            return;
          }
          e.stopPropagation();
          useTwin.setState({ selectedZoneId: zone.id });
        }}
      >
        <meshStandardMaterial
          color={zone.fill_color || "#2f6fed"}
          transparent
          opacity={selected ? Math.min(0.32, (zone.fill_opacity ?? 0.12) + 0.12) : (zone.fill_opacity ?? 0.12)}
          roughness={0.8}
          depthWrite={false}
          side={THREE.DoubleSide}
        />
      </mesh>
      {gridGeo && (
        <lineSegments geometry={gridGeo}>
          <lineBasicMaterial color={zone.grid_color || "#2f6fed"} transparent opacity={selected ? 0.9 : (zone.grid_opacity ?? 0.65)} />
        </lineSegments>
      )}
      <Html position={[cx, 0.08, cz]} center zIndexRange={[3, 0]}>
        <div
          onClick={() => !drawing && useTwin.setState({ selectedZoneId: zone.id })}
          style={{
            background: selected ? "#1d4ed8" : "rgba(255,255,255,0.92)",
            color: selected ? "#fff" : "#1e293b",
            border: `1px solid ${zone.fill_color || "#2f6fed"}`,
            borderRadius: 5,
            padding: "2px 7px",
            fontSize: 11,
            fontWeight: 600,
            whiteSpace: "nowrap",
            cursor: "pointer",
            boxShadow: "0 1px 4px rgba(0,0,0,0.12)",
          }}
        >
          {zone.name} · {zone.metrics?.total_tiles ?? 0} tiles
        </div>
      </Html>
    </group>
  );
}

function PartitionWall({ wall }: { wall: any }) {
  const [sx, sz] = wall.start;
  const [ex, ez] = wall.end;
  const dx = ex - sx;
  const dz = ez - sz;
  const len = Math.hypot(dx, dz);
  if (len < 0.005) return null;
  const cx = (sx + ex) / 2;
  const cz = (sz + ez) / 2;
  const h = Number(wall.height ?? 0.9);
  const t = Number(wall.thickness ?? 0.08);
  const angle = Math.atan2(-dz, dx);
  return (
    <mesh position={[cx, h / 2, cz]} rotation-y={angle} castShadow receiveShadow name={`wall:${wall.id}`}>
      <boxGeometry args={[len, h, t]} />
      <meshStandardMaterial color={wall.color || "#64748b"} roughness={0.75} metalness={0.1} transparent opacity={0.85} />
    </mesh>
  );
}

function DrawPreview() {
  const pts: [number, number][] = useTwin((s: any) => s.drawPoints);
  const geo = useMemo(() => {
    if (pts.length < 2) return null;
    const arr: number[] = [];
    for (let i = 0; i < pts.length; i++) arr.push(pts[i][0], 0.06, pts[i][1]);
    if (pts.length >= 3) arr.push(pts[0][0], 0.06, pts[0][1]);
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(arr, 3));
    return g;
  }, [JSON.stringify(pts)]); // eslint-disable-line
  if (!pts.length) return null;
  return (
    <group>
      {pts.map((p, i) => (
        <mesh key={i} position={[p[0], 0.08, p[1]]}>
          <sphereGeometry args={[0.14, 14, 14]} />
          <meshBasicMaterial color={i === 0 ? "#16a34a" : "#e8890c"} />
        </mesh>
      ))}
      {geo && (
        <line>
          <primitive object={geo} attach="geometry" />
          <lineBasicMaterial color="#e8890c" linewidth={2} />
        </line>
      )}
    </group>
  );
}

function CustomFloorSlab({ room, onPointerMove, onPointerUp, onClick }: any) {
  const pts: [number, number][] | null = Array.isArray(room.points) && room.points.length >= 3 ? room.points : null;
  const thickness = Number(room.thickness ?? 0.15);
  const elev = Number(room.elevation ?? 0.0);
  const matProps = useMemo(() => {
    switch (room.material) {
      case "glossy": return { roughness: 0.15, metalness: 0.1 };
      case "metallic": return { roughness: 0.3, metalness: 0.7 };
      case "concrete": return { roughness: 0.92, metalness: 0.02 };
      case "epoxy": return { roughness: 0.28, metalness: 0.05 };
      default: return { roughness: 0.7, metalness: 0.05 };
    }
  }, [room.material]);
  const geo = useMemo(() => {
    if (!pts) return null;
    const sh = new THREE.Shape();
    sh.moveTo(pts[0][0], -pts[0][1]);
    for (let i = 1; i < pts.length; i++) sh.lineTo(pts[i][0], -pts[i][1]);
    sh.closePath();
    const g = new THREE.ExtrudeGeometry(sh, { depth: thickness, bevelEnabled: false });
    g.rotateX(-Math.PI / 2);
    return g;
  }, [JSON.stringify(pts), thickness]); // eslint-disable-line

  const opacity = Number(room.opacity ?? 1.0);
  if (geo) {
    return (
      <mesh geometry={geo} position={[0, elev - thickness, 0]} receiveShadow onPointerMove={onPointerMove} onPointerUp={onPointerUp} onClick={onClick} name="floor:custom">
        <meshStandardMaterial color={room.floor_color || "#d9e0e8"} transparent={opacity < 1} opacity={opacity} {...matProps} />
      </mesh>
    );
  }
  return (
    <mesh position={[0, elev - thickness / 2, 0]} receiveShadow onPointerMove={onPointerMove} onPointerUp={onPointerUp} onClick={onClick} name="floor:rect">
      <boxGeometry args={[room.w, thickness, room.d]} />
      <meshStandardMaterial color={room.floor_color || "#d9e0e8"} transparent={opacity < 1} opacity={opacity} {...matProps} />
    </mesh>
  );
}

// ------------------------------------------------------------------ world
function World() {
  const scene = useTwin((s: any) => s.scene);
  const mode = useTwin((s: any) => s.mode);
  const carry = useTwin((s: any) => s.carry);
  const cursor = useTwin((s: any) => s.cursor);
  const drawing = useTwin((s: any) => s.drawing);
  const room = scene.room;
  const carried = carry && scene.racks.find((r: any) => r.id === carry.id);
  const others = scene.racks.filter((r: any) => r.layout.placed && r.id !== carry?.id).map((r: any) => r.layout);
  const gres = carried && cursor ? checkGridPlacement({ x: cursor[0], z: cursor[1], rotation: carry.rotation }, others, room, scene.zones || []) : null;
  const ghost = gres ? gres.snapped : null;

  const place = async () => {
    const st = useTwin.getState();
    if ((rig as any).controls) (rig as any).controls.enabled = true;
    if (!carry) return;
    if (!ghost || !gres?.ok) {
      useTwin.setState({ carry: null });
      return st.say(gres?.why || "Cannot place rack outside the floor or overlapping another rack.", true);
    }
    st.setSaveState("saving");
    try {
      const res: any = await api.saveRacPlacement(carry.id, {
        position_x: ghost.x,
        position_y: Number(carried?.layout?.position_y ?? 0),
        position_z: ghost.z,
        rotation_y: ghost.rotation,
        is_placed: true,
        auto_snap: false,
      });
      useTwin.setState({ carry: null });
      await st.load();
      st.setSaveState("saved");
      const zu = res?.zone_update;
      const msg = zu?.zone_name
        ? `Placed ${carried?.name || carry.id} in ${zu.zone_name}`
        : `Placed ${carried?.name || carry.id} (unassigned — outside zones)`;
      st.say(msg);
    } catch (e: any) {
      useTwin.setState({ carry: null });
      st.setSaveState("failed", e.message || "Failed to save placement");
      st.say(e.message, true);
    }
  };
  const border = (x: number, z: number, w: number, d: number) => <mesh position={[x, 0.2, z]} receiveShadow><boxGeometry args={[w, 0.4, d]} /><meshStandardMaterial color="#c9ccd1" roughness={0.8} /></mesh>;
  return (
    <>
      <ambientLight intensity={0.6} /><directionalLight position={[8, 16, 6]} intensity={1.5} castShadow shadow-mapSize={[1024, 1024]}
        shadow-camera-left={-14} shadow-camera-right={14} shadow-camera-top={14} shadow-camera-bottom={-14} />
      {/* procedural studio lighting: no external HDR download, works offline / on an intranet */}
      <Environment resolution={256}>
        <Lightformer intensity={2.2} position={[0, 6, 0]} rotation-x={Math.PI / 2} scale={[14, 14, 1]} />
        <Lightformer intensity={1.4} position={[0, 3, 8]} scale={[16, 4, 1]} />
        <Lightformer intensity={1.4} position={[0, 3, -8]} rotation-y={Math.PI} scale={[16, 4, 1]} />
        <Lightformer intensity={1.0} position={[-9, 3, 0]} rotation-y={Math.PI / 2} scale={[14, 4, 1]} />
        <Lightformer intensity={1.0} position={[9, 3, 0]} rotation-y={-Math.PI / 2} scale={[14, 4, 1]} />
      </Environment>
      <CustomFloorSlab room={room}
        onPointerMove={(e: any) => carry && useTwin.setState({ cursor: [e.point.x, e.point.z] })}
        onPointerUp={() => { if (carry) place(); }}
        onClick={(e: any) => {
          if (drawing) {
            e.stopPropagation();
            const cur = useTwin.getState().drawPoints || [];
            useTwin.setState({ drawPoints: [...cur, [Number(e.point.x.toFixed(3)), Number(e.point.z.toFixed(3))]] });
            return;
          }
          if (carry) place();
        }} />
      {room.wall_visible !== false && !(Array.isArray(room.points) && room.points.length >= 3) && <>{border(0, -room.d / 2, room.w, 0.12)}{border(0, room.d / 2, room.w, 0.12)}{border(-room.w / 2, 0, 0.12, room.d)}{border(room.w / 2, 0, 0.12, room.d)}</>}
      {(scene.zones || []).map((z: any) => <ZoneFloor key={z.id} zone={z} onPlace={place} />)}
      {(scene.walls || []).map((w: any) => <PartitionWall key={w.id} wall={w} />)}
      {drawing && <DrawPreview />}
      {scene.racks.filter((r: any) => r.layout.placed).map((r: any) => <Rack key={r.id} rack={r} />)}
      {ghost && carried && gres && (
        <>
          <mesh position={[ghost.x, 1, ghost.z]} rotation-y={(ghost.rotation * Math.PI) / 180}>
            <boxGeometry args={[RACK_W, 2, RACK_D]} /><meshStandardMaterial color={gres.ok ? BLUE : "#e5484d"} transparent opacity={0.55} />
          </mesh>
          {gres.cells.map(([ix, iz], idx) => {
            const bad = !gres.ok && gres.conflictCells.some(([cx, cz]) => cx === ix && cz === iz);
            return (
              <mesh key={idx} rotation-x={-Math.PI / 2} position={[(ix + 0.5) * gres.gx, 0.028, (iz + 0.5) * gres.gz]}>
                <planeGeometry args={[gres.gx * 0.94, gres.gz * 0.94]} />
                <meshBasicMaterial color={bad || !gres.ok ? "#e5484d" : "#2563eb"} transparent opacity={0.35} />
              </mesh>
            );
          })}
        </>
      )}
    </>
  );
}

export default function Scene({ active }: { active: boolean }) {
  const scene = useTwin((s: any) => s.scene);
  const navMode = useTwin((s: any) => s.navMode);
  const maxDist = useMemo(() => {
    if (!scene?.room) return 120;
    const pl = (scene.racks || []).filter((r: any) => r.layout?.placed).map((r: any) => r.layout);
    const b = floorBounds(scene.room, pl, scene.zones || []);
    return Math.max(80, b.span * 3.5);
  }, [scene]);
  const mouseButtons = useMemo(() => (
    navMode === "pan"
      ? { LEFT: THREE.MOUSE.PAN, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.ROTATE }
      : { LEFT: THREE.MOUSE.ROTATE, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.PAN }
  ), [navMode]);
  const wrapRef = useRef<HTMLDivElement>(null);
  const tipRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const updateTip = (name: string | null, clientX: number, clientY: number) => {
      const tip = tipRef.current;
      const wrap = wrapRef.current;
      if (!tip || !wrap) return;
      if (!name) {
        tip.style.display = "none";
        return;
      }
      if (tip.textContent !== name) tip.textContent = name;
      tip.style.display = "block";
      const rect = wrap.getBoundingClientRect();
      const tw = tip.offsetWidth || 80;
      const th = tip.offsetHeight || 24;
      const pad = 8;
      const offset = 12;
      let x = clientX - rect.left + offset;
      let y = clientY - rect.top + offset;
      if (x + tw + pad > rect.width) x = clientX - rect.left - tw - offset;
      if (y + th + pad > rect.height) y = clientY - rect.top - th - offset;
      x = Math.max(pad, Math.min(rect.width - tw - pad, x));
      y = Math.max(pad, Math.min(rect.height - th - pad, y));
      tip.style.transform = `translate3d(${Math.round(x)}px, ${Math.round(y)}px, 0)`;
    };
    _rackTooltip = updateTip;
    return () => { if (_rackTooltip === updateTip) _rackTooltip = null; };
  }, []);

  const clientToFloor = (clientX: number, clientY: number): [number, number] | null => {
    const cam = rig.camera;
    const el = wrapRef.current;
    if (!cam || !el) return null;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return null;
    const ndc = new THREE.Vector2(
      ((clientX - rect.left) / rect.width) * 2 - 1,
      -((clientY - rect.top) / rect.height) * 2 + 1,
    );
    const raycaster = new THREE.Raycaster();
    raycaster.setFromCamera(ndc, cam);
    const elev = Number(scene?.room?.elevation ?? 0);
    const plane = new THREE.Plane(new THREE.Vector3(0, 1, 0), -elev);
    const hit = new THREE.Vector3();
    if (!raycaster.ray.intersectPlane(plane, hit)) return null;
    return [hit.x, hit.z];
  };

  const handleDragOver = (e: React.DragEvent<HTMLDivElement>) => {
    const st = useTwin.getState();
    const types = Array.from(e.dataTransfer?.types || []);
    if (!types.includes("application/x-iitm-rac") && !st.carry) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
    const pt = clientToFloor(e.clientX, e.clientY);
    if (pt) useTwin.setState({ cursor: pt });
  };

  const handleDrop = async (e: React.DragEvent<HTMLDivElement>) => {
    const st = useTwin.getState();
    const racId = e.dataTransfer?.getData("application/x-iitm-rac") || st.carry?.id;
    if (!racId || !st.scene) return;
    e.preventDefault();
    const pt = clientToFloor(e.clientX, e.clientY);
    if (!pt) {
      useTwin.setState({ carry: null });
      st.say("Could not map drop location onto the 3D floor.", true);
      return;
    }
    const rotation = st.carry?.id === racId ? (st.carry.rotation || 0) : 0;
    const others = (st.scene.racks || [])
      .filter((r: any) => r.layout?.placed && r.id !== racId)
      .map((r: any) => r.layout);
    const gres = checkGridPlacement({ x: pt[0], z: pt[1], rotation }, others, st.scene.room, st.scene.zones || []);
    if (!gres.ok) {
      useTwin.setState({ carry: null, cursor: null });
      st.say(gres.why || "Cannot place rack here (outside floor or overlapping another rack).", true);
      return;
    }
    const rackRec = (st.scene.racks || []).find((r: any) => r.id === racId);
    st.setSaveState("saving");
    try {
      const res: any = await api.saveRacPlacement(racId, {
        position_x: gres.snapped.x,
        position_y: Number(rackRec?.layout?.position_y ?? 0),
        position_z: gres.snapped.z,
        rotation_y: gres.snapped.rotation,
        is_placed: true,
        auto_snap: false,
      });
      useTwin.setState({ carry: null, cursor: null });
      await st.load();
      st.setSaveState("saved");
      const zu = res?.zone_update;
      const msg = zu?.zone_name
        ? `Placed ${rackRec?.name || racId} in ${zu.zone_name}`
        : `Placed ${rackRec?.name || racId} (unassigned — outside zones)`;
      st.say(msg);
    } catch (err: any) {
      useTwin.setState({ carry: null, cursor: null });
      st.setSaveState("failed", err.message || "Failed to place RAC.");
      st.say(err.message || "Failed to place RAC.", true);
    }
  };

  return (
    <div
      ref={wrapRef}
      onDragOver={handleDragOver}
      onDrop={handleDrop}
      onPointerLeave={() => { if (tipRef.current) tipRef.current.style.display = "none"; }}
      style={{ position: "relative", width: "100%", height: "100%" }}
    >
      <div
        ref={tipRef}
        role="tooltip"
        style={{
          display: "none",
          position: "absolute",
          top: 0,
          left: 0,
          pointerEvents: "none",
          zIndex: 35,
          padding: "4px 8px",
          borderRadius: 6,
          background: "rgba(15, 23, 42, 0.88)",
          color: "#ffffff",
          fontSize: 12,
          fontWeight: 600,
          lineHeight: 1.2,
          whiteSpace: "nowrap",
          boxShadow: "0 4px 12px rgba(15, 23, 42, 0.2)",
        }}
      />
      <Canvas shadows camera={{ position: [8, 7, 9], fov: 40, near: 0.1, far: 4000 }} gl={{ antialias: true }} frameloop={active ? "always" : "never"}
        onPointerMissed={() => { const s = useTwin.getState(); if (s.mode === "explore" && !s.carry && s.machineId) useTwin.setState({ machineId: null, highlight: { machineIds: [], pduIds: [], rackIds: [], source: null } }); }}>
        {scene && <World />}
        <OrbitControls
          makeDefault
          maxPolarAngle={Math.PI / 2.02}
          enableDamping
          dampingFactor={0.08}
          enableZoom
          zoomSpeed={1.0}
          enablePan
          panSpeed={1.0}
          screenSpacePanning={false}
          minDistance={0.6}
          maxDistance={maxDist}
          mouseButtons={mouseButtons}
        />
        <Bridge active={active} maxDist={maxDist} />
      </Canvas>
    </div>
  );
}
