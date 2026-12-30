import { describe, expect, it } from "vitest";
import {
  BASE, PDU_CAPACITY, PDU_DIM, UH, approachPoint, boxesOverlap, cablePoints, checkPlacement, footprint, localToWorld,
  machineBox, overviewCamera, pduSlot, pduTap,
} from "../twin/geometry.ts";

describe("vertical PDU geometry", () => {
  it("is a tall, narrow strip (vertical, not horizontal)", () => {
    const s = pduSlot(0);
    expect(s.box.size[1]).toBeGreaterThan(1.0);
    expect(s.box.size[1]).toBeGreaterThan(s.box.size[0] * 10);
    expect(s.box.size[1]).toBeGreaterThan(s.box.size[2] * 10);
  });
  it("never overlaps any machine position, in any slot, for any U range", () => {
    for (let i = 0; i < PDU_CAPACITY; i++) {
      const slot = pduSlot(i);
      for (let lo = 1; lo <= 42; lo += 1) for (const n of [1, 2, 4, 10]) {
        if (lo + n - 1 > 42) continue;
        expect(boxesOverlap(slot.box, machineBox(lo, lo + n - 1))).toBe(false);
      }
    }
  });
  it("PDU slots do not overlap each other and fit inside the rack depth", () => {
    for (let i = 0; i < PDU_CAPACITY; i++) {
      const a = pduSlot(i);
      expect(Math.abs(a.box.center[2]) + a.box.size[2] / 2).toBeLessThanOrEqual(0.5);
      expect(Math.abs(a.box.center[0]) + a.box.size[0] / 2).toBeLessThanOrEqual(0.3);
      for (let j = i + 1; j < PDU_CAPACITY; j++) expect(boxesOverlap(a.box, pduSlot(j).box)).toBe(false);
    }
    expect(pduSlot(PDU_CAPACITY)).toBeNull();
  });
});

describe("machine placement and cables", () => {
  it("places P1 at the bottom and P42 at the top, height = number of U", () => {
    const b1 = machineBox(1, 1), b42 = machineBox(42, 42), b2 = machineBox(39, 40);
    expect(b1.center[1]).toBeCloseTo(BASE + UH / 2, 5);
    expect(b42.center[1]).toBeGreaterThan(b1.center[1]);
    expect(b2.size[1]).toBeCloseTo(2 * UH - 0.004, 5);
  });
  it("machines in different U ranges never overlap", () => {
    expect(boxesOverlap(machineBox(39, 40), machineBox(35, 38))).toBe(false);
  });
  it("a cable runs from the machine's rear face to the PDU tap at machine height", () => {
    const mb = machineBox(39, 40);
    for (const i of [0, 1, 2, 3]) for (const branch of [1, 2]) {
      const slot = pduSlot(i), pts = cablePoints(mb, slot, branch);
      expect(pts[0][2]).toBeCloseTo(-0.3, 5);                       // starts on the rear face
      expect(pts[0][1]).toBeGreaterThan(mb.center[1] - mb.size[1] / 2);
      expect(pts[0][1]).toBeLessThan(mb.center[1] + mb.size[1] / 2);
      const tap = pduTap(slot, pts[0][1]);
      expect(pts[pts.length - 1]).toEqual(tap);                      // ends on the PDU
      expect(Math.sign(tap[0])).toBe(slot.side);
    }
  });
  it("the cable end stays inside the strip's height even for machines at the extremes", () => {
    const slot = pduSlot(0);
    for (const u of [1, 42]) { const t = pduTap(slot, machineBox(u, u).center[1]); expect(t[1]).toBeGreaterThanOrEqual(PDU_DIM.y0); expect(t[1]).toBeLessThanOrEqual(PDU_DIM.y0 + PDU_DIM.h); }
  });
});

describe("floor layout and camera helpers", () => {
  const room = { w: 20, d: 15 };
  it("rejects overlapping and out-of-room racks", () => {
    expect(checkPlacement({ x: 0, z: 0, rotation: 0 }, [{ x: 0.3, z: 0, rotation: 0 }], room).ok).toBe(false);
    expect(checkPlacement({ x: 0, z: 0, rotation: 0 }, [{ x: 1.2, z: 0, rotation: 0 }], room).ok).toBe(true);
    expect(checkPlacement({ x: 10, z: 0, rotation: 0 }, [], room).ok).toBe(false);
  });
  it("rotating 90° swaps the footprint", () => {
    const f0 = footprint({ x: 0, z: 0, rotation: 0 }), f90 = footprint({ x: 0, z: 0, rotation: 90 });
    expect(f0[2] - f0[0]).toBeCloseTo(f90[3] - f90[1], 5);
  });
  it("local→world respects rack rotation; the front of a rack rotated 90° faces +x", () => {
    const p = localToWorld({ x: 2, z: 1, rotation: 90 }, [0, 0.5, 1]);
    expect(p[0]).toBeCloseTo(3, 5); expect(p[2]).toBeCloseTo(1, 5);
  });
  it("approach point stays clear of neighbouring racks and in front of the target", () => {
    const rack = { x: 0, z: 0, rotation: 0 }, other = { x: 0, z: 3.4, rotation: 0 };
    const p = approachPoint(rack, [0, 1, 0], 3.6, 1.4, [other], 0);
    const [a0, b0, a1, b1] = footprint(other);
    expect(p[0] > a0 - 0.4 && p[0] < a1 + 0.4 && p[2] > b0 - 0.4 && p[2] < b1 + 0.4).toBe(false);
  });
  it("overview camera frames the racks", () => {
    const c = overviewCamera([{ x: -0.9, z: 0, rotation: 0 }, { x: 0.9, z: 0, rotation: 0 }]);
    expect(c.target[0]).toBeCloseTo(0, 5); expect(c.position[1]).toBeGreaterThan(2);
  });
});
