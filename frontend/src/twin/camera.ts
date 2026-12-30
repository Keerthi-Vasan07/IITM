// Camera director: smooth, interruptible travel between the full view, a rack and a machine.
import gsap from "gsap";
import * as THREE from "three";
import { useTwin } from "./store";
import { approachPoint, floorBounds, localToWorld, machineBox, overviewCamera, Vec3, Placement } from "./geometry";

export const rig: { camera?: THREE.PerspectiveCamera; controls?: any } = {};
let timeline: gsap.core.Timeline | null = null;
let cancelCurrent: (() => void) | null = null;

/** Cancel any running camera move.  The pending flight resolves as "not completed" so callers stop their sequence. */
export function stopCamera() {
  timeline?.kill(); timeline = null;
  const c = cancelCurrent; cancelCurrent = null;
  if (c) c();
}

const v3 = (a: Vec3) => new THREE.Vector3(a[0], a[1], a[2]);
const clamp = (x: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, x));

function placedOthers(exceptId?: string): Placement[] {
  const pl = useTwin.getState().placements();
  return Object.entries(pl).filter(([id, p]: any) => p.placed && id !== exceptId).map(([, p]: any) => p);
}

/** Move along a smooth curve to `pos` while the look-at point eases to `target`. */
function travelTo(pos: Vec3, target: Vec3, via: Vec3[] = [], duration = 1.6): Promise<boolean> {
  return new Promise((resolve) => {
    const { camera, controls } = rig;
    if (!camera || !controls) return resolve(false);
    const from = camera.position.clone(), t0 = controls.target.clone();
    const curve = new THREE.CatmullRomCurve3([from, ...via.map(v3), v3(pos)], false, "catmullrom", 0.4);
    const proxy = { t: 0 };
    const to = v3(target), p = new THREE.Vector3();
    useTwin.setState({ camBusy: true });
    cancelCurrent = () => { useTwin.setState({ camBusy: false }); resolve(false); };
    timeline = gsap.timeline({ onComplete: () => { timeline = null; cancelCurrent = null; useTwin.setState({ camBusy: false }); resolve(true); } });
    timeline.to(proxy, {
      t: 1, duration, ease: "power2.inOut",
      onUpdate: () => {
        curve.getPoint(proxy.t, p);
        camera.position.copy(p);
        controls.target.lerpVectors(t0, to, proxy.t);
        controls.update();
      },
    });
  });
}

export function goOverview(duration = 1.6) {
  const st = useTwin.getState();
  const pl = Object.values(st.placements()).filter((p: any) => p.placed) as Placement[];
  const room = st.scene?.room;
  const zones = st.scene?.zones || [];
  const fov = rig.camera?.fov ?? 40;
  const aspect = rig.camera?.aspect ?? (window.innerWidth / Math.max(1, window.innerHeight));
  const c = overviewCamera(pl, room, zones, fov, aspect);
  stopCamera();
  return travelTo(c.position, c.target, [], duration);
}

/** Fit the entire floor in the viewport without clearing selection. */
export function fitToView(duration = 0.9) {
  return goOverview(duration);
}

/** Smoothly zoom in (factor < 1) or out (factor > 1) relative to the current OrbitControls target. */
export function zoomBy(factor: number, duration = 0.25) {
  const { camera, controls } = rig;
  if (!camera || !controls) return Promise.resolve(false);
  stopCamera();
  const target = controls.target.clone();
  const offset = camera.position.clone().sub(target);
  const curDist = offset.length() || 1;
  const minD = controls.minDistance ?? 0.6;
  const maxD = controls.maxDistance ?? 200;
  const nextDist = clamp(curDist * factor, minD, maxD);
  offset.setLength(nextDist);
  const nextPos: Vec3 = [target.x + offset.x, Math.max(0.25, target.y + offset.y), target.z + offset.z];
  return travelTo(nextPos, [target.x, target.y, target.z], [], duration);
}

export function topView(duration = 1.4) {
  const st = useTwin.getState();
  const pl = Object.values(st.placements()).filter((p: any) => p.placed) as Placement[];
  const b = floorBounds(st.scene?.room, pl, st.scene?.zones || []);
  const fov = rig.camera?.fov ?? 40;
  const aspect = rig.camera?.aspect ?? (window.innerWidth / Math.max(1, window.innerHeight));
  const tanHalfV = Math.tan(((fov * Math.PI) / 180) / 2);
  const tanHalfH = tanHalfV * Math.max(0.4, aspect);
  const dist = Math.max((b.depth / 2) / tanHalfV, (b.width / 2) / tanHalfH, 8) * 1.12;
  stopCamera();
  return travelTo([b.cx, b.elev + dist, b.cz + 0.01], [b.cx, b.elev, b.cz], [], duration);
}

/** Face a rack: stand in front of it, looking at its middle. */
export function focusRack(rackId: string, duration?: number, angleDeg = 22) {
  const st = useTwin.getState(), pl = st.placements()[rackId];
  if (!pl || !rig.camera) return Promise.resolve(false);
  const h = st.rackById(rackId) ? 1.0 : 1.0;
  const target = localToWorld(pl, [0, h, 0]);
  const pos = approachPoint(pl, target, angleDeg > 90 || angleDeg < -90 ? 3.2 : 3.6, 1.35, placedOthers(rackId), angleDeg);
  return flyVia(pos, target, duration);
}

function flyVia(pos: Vec3, target: Vec3, duration?: number) {
  stopCamera();
  const cam = rig.camera!;
  const d = cam.position.distanceTo(v3(pos));
  // rise above the racks (2 m) when crossing the room so the path never cuts through a cabinet
  const via: Vec3[] = d > 3.5 ? [[(cam.position.x + pos[0]) / 2, Math.max(3.2, cam.position.y, pos[1] + 1.4), (cam.position.z + pos[2]) / 2]] : [];
  return travelTo(pos, target, via, duration ?? clamp(0.9 + d / 7, 1.1, 2.6));
}

/** Rack first, then machine: two-stage approach used by search/selection. */
export async function focusMachine(machineId: string) {
  const st = useTwin.getState(), m = st.machineById(machineId);
  if (!m || !m.placed || !rig.camera) return;
  const rackPl = st.placements()[m.rac_id];
  if (!rackPl || !rackPl.placed) return;
  const seg = m.segments[0], last = m.segments[m.segments.length - 1];
  const box = machineBox(seg[0], last[1]);
  const mc = localToWorld(rackPl, box.center);
  const rackMid = localToWorld(rackPl, [0, 1.0, 0]);
  stopCamera();
  const inRackAlready = st.inspectRack === m.rac_id && rig.camera.position.distanceTo(v3(rackMid)) < 4.2;
  if (!inRackAlready) {
    const approach = approachPoint(rackPl, rackMid, 4.2, 1.7, placedOthers(m.rac_id), 25);
    if (!(await flyVia(approach, rackMid))) return;               // interrupted (user grabbed the controls / picked another target)
  }
  if (useTwin.getState().machineId !== machineId) return;        // user picked something else meanwhile
  useTwin.setState({ inspectRack: m.rac_id });
  const close = approachPoint(rackPl, mc, 2.5 + box.size[1] * 0.8, mc[1] + 0.3, placedOthers(m.rac_id), 32);
  // keep the machine clear of the results list that docks on the left: aim slightly left of it
  const dir = v3(mc).sub(v3(close)).setY(0).normalize();
  const shift = useTwin.getState().entity ? 0.45 : 0.1;
  const aim: Vec3 = [mc[0] + dir.z * shift, mc[1], mc[2] - dir.x * shift];
  await flyVia(close, aim, inRackAlready ? 1.1 : 1.2);
}
