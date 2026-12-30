// Pure geometry helpers for the 3D scene (no React / WebGL) so they can be unit-tested.
// Rack-local frame: origin = floor centre of the rack footprint, +x right, +y up, +z toward the FRONT.
export const UH = 0.04445;        // 1U in metres
export const BASE = 0.07;         // plinth below U1
export const MACH_W = 0.48;
export const MACH_D = 0.6;        // machines sit centred in the rack depth
export const RACK_W = 0.6;
export const RACK_D = 1.0;

export type Vec3 = [number, number, number];
export type Box = { center: Vec3; size: Vec3 };

export const rackHeight = (totalU: number) => Math.max(2.0, BASE + totalU * UH + 0.06);

/** Box of a machine segment covering rack positions lo..hi (P1 = bottom, as in the workbook). */
export function machineBox(lo: number, hi: number): Box {
  const n = hi - lo + 1;
  return { center: [0, BASE + (lo - 1 + n / 2) * UH, 0], size: [MACH_W, n * UH - 0.004, MACH_D] };
}

// ---- vertical (0U) PDU strips mounted on the rear vertical rails
export const PDU_DIM = { w: 0.045, d: 0.045, h: 1.6, y0: 0.2, x: 0.255, z0: -0.3475, pitch: 0.05, perSide: 3 };
export const PDU_CAPACITY = PDU_DIM.perSide * 2;

export type PduSlot = { index: number; side: -1 | 1; k: number; box: Box };
/** i-th PDU of a rack -> slot.  Sides alternate (a layout choice, not recorded data). null = no free slot. */
export function pduSlot(i: number): PduSlot | null {
  if (i < 0 || i >= PDU_CAPACITY) return null;
  const side: -1 | 1 = i % 2 === 0 ? -1 : 1;
  const k = Math.floor(i / 2);
  return {
    index: i, side, k,
    box: { center: [side * PDU_DIM.x, PDU_DIM.y0 + PDU_DIM.h / 2, PDU_DIM.z0 - PDU_DIM.pitch * k], size: [PDU_DIM.w, PDU_DIM.h, PDU_DIM.d] },
  };
}

export const boxesOverlap = (a: Box, b: Box, eps = 1e-6) =>
  [0, 1, 2].every((i) => Math.abs(a.center[i] - b.center[i]) < (a.size[i] + b.size[i]) / 2 - eps);

/** Tap point on the inner face of a PDU strip at a given height (clamped to the strip). */
export function pduTap(slot: PduSlot, y: number): Vec3 {
  const lo = PDU_DIM.y0 + 0.04, hi = PDU_DIM.y0 + PDU_DIM.h - 0.04;
  return [slot.side * (PDU_DIM.x - PDU_DIM.w / 2), Math.min(hi, Math.max(lo, y)), slot.box.center[2]];
}

/** Control points (rack-local) of the cable from a machine's rear inlet to its PDU tap. */
export function cablePoints(mbox: Box, slot: PduSlot, branch: number): Vec3[] {
  const dy = branch === 1 ? 0.012 : -0.012;
  const y = mbox.center[1] + Math.max(-mbox.size[1] / 2 + 0.008, Math.min(mbox.size[1] / 2 - 0.008, dy));
  const rear = -MACH_D / 2;
  const inlet: Vec3 = [slot.side * (branch === 1 ? 0.07 : 0.12), y, rear];
  const tap = pduTap(slot, y);
  // leaves the rear face, drops into a slack loop behind the machines, then comes forward onto the PDU
  const out: Vec3 = [inlet[0], y - 0.02, rear - 0.045];
  const loop: Vec3 = [inlet[0] + slot.side * 0.05, y - 0.07, rear - 0.125];
  const near: Vec3 = [tap[0] - slot.side * 0.035, y - 0.03, tap[2] - 0.05];
  const plug: Vec3 = [tap[0] - slot.side * 0.012, y - 0.004, tap[2]];
  return [inlet, out, loop, near, plug, tap];
}

// ---- rack placement on the floor (metres, room centred on the origin)
export type Placement = { x: number; z: number; rotation: number };
export const footprint = (p: Placement) => {
  const [w, d] = p.rotation % 180 === 0 ? [RACK_W, RACK_D] : [RACK_D, RACK_W];
  return [p.x - w / 2, p.z - d / 2, p.x + w / 2, p.z + d / 2];
};
export function checkPlacement(p: Placement, others: Placement[], room: { w: number; d: number }) {
  const [a0, b0, a1, b1] = footprint(p);
  if (a0 < -room.w / 2 || a1 > room.w / 2 || b0 < -room.d / 2 || b1 > room.d / 2) return { ok: false, why: "Outside the room" };
  for (const o of others) {
    const [c0, d0, c1, d1] = footprint(o);
    if (a0 < c1 && a1 > c0 && b0 < d1 && b1 > d0) return { ok: false, why: "Overlaps another rack" };
  }
  return { ok: true, why: "" };
}
export const snap = (v: number, grid: number) => Math.round(Math.round(v / grid) * grid * 10000) / 10000;

const FT_TO_M = 0.6096;

export function pointInPolygon(x: number, z: number, pts: [number, number][]): boolean {
  let inside = false;
  for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
    const [xi, zi] = pts[i], [xj, zj] = pts[j];
    if ((zi > z) !== (zj > z) && x < ((xj - xi) * (z - zi)) / (zj - zi || 1e-12) + xi) inside = !inside;
  }
  return inside;
}

export function gridStepAt(x: number, z: number, room: { grid: number }, zones: any[] = []): [number, number] {
  for (const zn of zones || []) {
    if (zn.points && zn.points.length >= 3 && pointInPolygon(x, z, zn.points)) {
      const gx = Number(zn.tile_w_ft || 1) * FT_TO_M;
      const gz = Number(zn.tile_l_ft || 1) * FT_TO_M;
      if (gx > 0.05 && gz > 0.05) return [gx, gz];
    }
  }
  return [room.grid, room.grid];
}

export function occupiedCells(p: Placement, gx: number, gz = gx): [number, number][] {
  const [a0, b0, a1, b1] = footprint(p);
  const eps = 1e-6;
  const ix0 = Math.floor((a0 + eps) / gx), ix1 = Math.floor((a1 - eps) / gx);
  const iz0 = Math.floor((b0 + eps) / gz), iz1 = Math.floor((b1 - eps) / gz);
  const out: [number, number][] = [];
  for (let ix = ix0; ix <= ix1; ix++) for (let iz = iz0; iz <= iz1; iz++) out.push([ix, iz]);
  return out;
}

export function checkGridPlacement(
  raw: Placement,
  others: Placement[],
  room: { w: number; d: number; grid: number; points?: [number, number][] | null },
  zones: any[] = [],
) {
  const [gx, gz] = gridStepAt(raw.x, raw.z, room, zones);
  const snapped: Placement = { x: snap(raw.x, gx), z: snap(raw.z, gz), rotation: raw.rotation };
  const [a0, b0, a1, b1] = footprint(snapped);
  const corners: [number, number][] = [[a0, b0], [a1, b0], [a1, b1], [a0, b1]];
  const inFloor = room.points && room.points.length >= 3
    ? corners.every(([cx, cz]) => pointInPolygon(cx, cz, room.points!))
    : a0 >= -room.w / 2 - 1e-6 && a1 <= room.w / 2 + 1e-6 && b0 >= -room.d / 2 - 1e-6 && b1 <= room.d / 2 + 1e-6;

  const cells = occupiedCells(snapped, gx, gz);
  const occSet = new Set<string>();
  for (const o of others) for (const [ix, iz] of occupiedCells(o, gx, gz)) occSet.add(`${ix},${iz}`);
  const conflictCells = cells.filter(([ix, iz]) => occSet.has(`${ix},${iz}`));
  const aabbOverlap = others.some((o) => {
    const [c0, d0, c1, d1] = footprint(o);
    return a0 < c1 && a1 > c0 && b0 < d1 && b1 > d0;
  });

  if (!inFloor) return { ok: false, why: "Outside the floor boundary", snapped, gx, gz, cells, conflictCells: cells };
  if (aabbOverlap || conflictCells.length > 0) {
    return { ok: false, why: "Overlaps occupied grid cell(s)", snapped, gx, gz, cells, conflictCells };
  }
  return { ok: true, why: "", snapped, gx, gz, cells, conflictCells: [] as [number, number][] };
}

function segsIntersect(a1: [number, number], a2: [number, number], b1: [number, number], b2: [number, number]): boolean {
  const ccw = (p1: [number, number], p2: [number, number], p3: [number, number]) =>
    (p3[1] - p1[1]) * (p2[0] - p1[0]) > (p2[1] - p1[1]) * (p3[0] - p1[0]);
  const onSeg = (p: [number, number], q: [number, number], r: [number, number]) =>
    Math.min(p[0], r[0]) - 1e-6 <= q[0] && q[0] <= Math.max(p[0], r[0]) + 1e-6 &&
    Math.min(p[1], r[1]) - 1e-6 <= q[1] && q[1] <= Math.max(p[1], r[1]) + 1e-6 &&
    Math.abs((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])) < 1e-5;
  if (onSeg(a1, b1, a2) || onSeg(a1, b2, a2) || onSeg(b1, a1, b2) || onSeg(b1, a2, b2)) return false;
  return ccw(a1, b1, b2) !== ccw(a2, b1, b2) && ccw(a1, a2, b1) !== ccw(a1, a2, b2);
}

function zonesOverlap(a: [number, number][], b: [number, number][]): boolean {
  const axs = a.map((p) => p[0]), azs = a.map((p) => p[1]);
  const bxs = b.map((p) => p[0]), bzs = b.map((p) => p[1]);
  if (Math.max(...axs) <= Math.min(...bxs) + 1e-4 || Math.max(...bxs) <= Math.min(...axs) + 1e-4 ||
      Math.max(...azs) <= Math.min(...bzs) + 1e-4 || Math.max(...bzs) <= Math.min(...azs) + 1e-4) return false;
  const cxA = axs.reduce((s, v) => s + v, 0) / a.length, czA = azs.reduce((s, v) => s + v, 0) / a.length;
  const cxB = bxs.reduce((s, v) => s + v, 0) / b.length, czB = bzs.reduce((s, v) => s + v, 0) / b.length;
  if (pointInPolygon(cxA, czA, b) || pointInPolygon(cxB, czB, a)) return true;
  for (let i = 0; i < a.length; i++) {
    for (let j = 0; j < b.length; j++) {
      if (segsIntersect(a[i], a[(i + 1) % a.length], b[j], b[(j + 1) % b.length])) return true;
    }
  }
  for (const [px, pz] of a) if (pointInPolygon(px + (cxA - px) * 0.02, pz + (czA - pz) * 0.02, b)) return true;
  for (const [px, pz] of b) if (pointInPolygon(px + (cxB - px) * 0.02, pz + (czB - pz) * 0.02, a)) return true;
  return false;
}

export function checkZoneMove(
  origPts: [number, number][],
  rawDx: number,
  rawDz: number,
  room: { w: number; d: number; grid: number; points?: [number, number][] | null },
  otherZones: { id: string; name?: string; points: [number, number][] }[],
  gridStep?: number,
) {
  const g = gridStep || room.grid || FT_TO_M;
  const dx = snap(rawDx, g);
  const dz = snap(rawDz, g);
  const moved: [number, number][] = origPts.map(([x, z]) => [Math.round((x + dx) * 10000) / 10000, Math.round((z + dz) * 10000) / 10000]);
  const inFloor = room.points && room.points.length >= 3
    ? moved.every(([x, z]) => pointInPolygon(x, z, room.points!))
    : moved.every(([x, z]) => Math.abs(x) <= room.w / 2 + 1e-4 && Math.abs(z) <= room.d / 2 + 1e-4);
  if (!inFloor) return { ok: false, why: "Zone cannot be placed outside the floor boundary.", moved, dx, dz };
  for (const oz of otherZones) {
    if (oz.points && oz.points.length >= 3 && zonesOverlap(moved, oz.points)) {
      return { ok: false, why: `Overlaps zone "${oz.name || oz.id}".`, moved, dx, dz };
    }
  }
  return { ok: true, why: "", moved, dx, dz };
}

// ---- transforms and camera framing
const rad = (deg: number) => (deg * Math.PI) / 180;
export function localToWorld(p: Placement, v: Vec3): Vec3 {
  const c = Math.cos(rad(p.rotation)), s = Math.sin(rad(p.rotation));
  return [p.x + v[0] * c + v[2] * s, v[1], p.z - v[0] * s + v[2] * c];
}
export const frontVector = (p: Placement): [number, number] => [Math.sin(rad(p.rotation)), Math.cos(rad(p.rotation))];

/** A camera position `dist` m from `target`, in front of the rack but turned by `angleDeg`, that is not inside another rack. */
export function approachPoint(rack: Placement, target: Vec3, dist: number, height: number, others: Placement[], angleDeg = 28): Vec3 {
  const base = Math.atan2(frontVector(rack)[0], frontVector(rack)[1]);
  const free = (x: number, z: number) => others.every((o) => {
    const [a0, b0, a1, b1] = footprint(o);
    return !(x > a0 - 0.4 && x < a1 + 0.4 && z > b0 - 0.4 && z < b1 + 0.4);
  });
  for (const off of [angleDeg, -angleDeg, 0, 50, -50, 80, -80, 180]) {
    const a = base + rad(off);
    const x = target[0] + Math.sin(a) * dist, z = target[2] + Math.cos(a) * dist;
    if (free(x, z)) return [x, height, z];
  }
  return [target[0] + Math.sin(base) * dist, height + 1.5, target[2] + Math.cos(base) * dist];
}

export type FloorBounds = {
  minX: number; maxX: number; minZ: number; maxZ: number;
  cx: number; cz: number; width: number; depth: number; span: number; elev: number;
};

/** Compute the world-space bounding box of the floor (and optionally placed racks / zones). */
export function floorBounds(room?: any, placements: Placement[] = [], zones: any[] = []): FloorBounds {
  let minX = Infinity, maxX = -Infinity, minZ = Infinity, maxZ = -Infinity;
  const expand = (x: number, z: number) => {
    if (Number.isFinite(x) && Number.isFinite(z)) {
      if (x < minX) minX = x; if (x > maxX) maxX = x;
      if (z < minZ) minZ = z; if (z > maxZ) maxZ = z;
    }
  };
  if (Array.isArray(room?.points) && room.points.length >= 3) {
    for (const pt of room.points) expand(Number(pt[0]), Number(pt[1]));
  } else if (room) {
    const hw = Number(room.w || 12) / 2, hd = Number(room.d || 10) / 2;
    expand(-hw, -hd); expand(hw, hd);
  }
  for (const z of zones || []) {
    if (Array.isArray(z?.points)) for (const pt of z.points) expand(Number(pt[0]), Number(pt[1]));
  }
  for (const p of placements || []) {
    expand(p.x - 0.6, p.z - 0.6); expand(p.x + 0.6, p.z + 0.6);
  }
  if (!Number.isFinite(minX)) { minX = -6; maxX = 6; minZ = -5; maxZ = 5; }
  const width = Math.max(2, maxX - minX);
  const depth = Math.max(2, maxZ - minZ);
  const elev = Number(room?.elevation ?? 0);
  return {
    minX, maxX, minZ, maxZ,
    cx: (minX + maxX) / 2,
    cz: (minZ + maxZ) / 2,
    width, depth,
    span: Math.max(width, depth, 4),
    elev,
  };
}

/** Camera that frames the entire floor (and every placed rack) from an isometric-ish angle. */
export function overviewCamera(
  placements: Placement[],
  room?: any,
  zones: any[] = [],
  fovDeg = 40,
  aspect = 1.6,
): { position: Vec3; target: Vec3 } {
  const b = floorBounds(room, placements, zones);
  const ty = b.elev + 0.6;
  const target: Vec3 = [b.cx, ty, b.cz];
  // Isometric-ish unit direction from target toward camera
  const dirX = 0.5, dirY = 0.55, dirZ = 0.9;
  const len = Math.hypot(dirX, dirY, dirZ);
  const fx = dirX / len, fy = dirY / len, fz = dirZ / len;
  // Camera right = normalize(worldUp x forward), camera up = forward x right
  const rxRaw = fz, rzRaw = -fx;
  const rLen = Math.hypot(rxRaw, rzRaw) || 1;
  const rx = rxRaw / rLen, rz = rzRaw / rLen;
  const ux = fy * rz, uy = fz * rx - fx * rz, uz = -fy * rx;

  const vFov = (fovDeg * Math.PI) / 180;
  const tanHalfV = Math.tan(vFov / 2);
  const tanHalfH = tanHalfV * Math.max(0.4, aspect);

  let maxH = 0, maxV = 0;
  const ys = [b.elev, b.elev + 2.2];
  for (const x of [b.minX, b.maxX]) {
    for (const y of ys) {
      for (const z of [b.minZ, b.maxZ]) {
        const dx = x - b.cx, dy = y - ty, dz = z - b.cz;
        const projX = Math.abs(dx * rx + dz * rz);
        const projY = Math.abs(dx * ux + dy * uy + dz * uz);
        if (projX > maxH) maxH = projX;
        if (projY > maxV) maxV = projY;
      }
    }
  }
  const dist = Math.max(maxV / tanHalfV, maxH / tanHalfH, 6) * 1.12;
  return { position: [b.cx + fx * dist, ty + fy * dist, b.cz + fz * dist], target };
}
