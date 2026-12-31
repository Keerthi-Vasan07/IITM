"""Data services for the 3D digital twin.

Everything here is derived from the same Dataset (graph) the query engine uses - there is no
second copy of the inventory.  The 3D scene only receives what it needs to draw; contact fields
never appear in the scene payload.

3D object identity
------------------
The models are generated procedurally from the data, so every 3D object carries the entity ID of the
record it represents: ``rack:RAC001``, ``machine:MACHINE0001``, ``pdu:PDU0001`` and
``cable:MACHINE0001>PDU0001``.  The mapping table (``mapping()``) lists every object with its entity ID
and display identifier, and reports entities that have no 3D representation (e.g. a machine with no
recorded rack position) instead of guessing a place for them.
"""
from __future__ import annotations

import json
import math
import os
import re
import threading
from pathlib import Path

from . import config, connections
from .access import Access
from .util import alnum_key, clean_number, is_missing, natural_key, norm_text, to_number

# ----- visual defaults (NOT inventory data; documented in docs/INTEGRATION.md)
ROOM_W, ROOM_D, GRID = 20.0, 15.0, 0.6096
RACK_W, RACK_D = 0.6, 1.0
U_HEIGHT, RACK_BASE = 0.04445, 0.07
_POS = re.compile(r"^\s*P?\s*(\d+)\s*$", re.I)

# entity type -> path to the machines it is associated with (relation, direction, to)
MACHINE_PATHS = {
    "MACHINE": [],
    "PERSON": [("ASSOCIATED_WITH", "forward", "MACHINE")],
    "RAC": [("INSTALLED_IN", "reverse", "MACHINE")],
    "PDU": [("CONNECTED_TO_PDU", "reverse", "MACHINE")],
    "SOCKET": [("CONNECTED_TO_SOCKET", "reverse", "PDU"), ("CONNECTED_TO_PDU", "reverse", "MACHINE")],
    "UPS": [("CONNECTED_TO_UPS", "reverse", "SOCKET"), ("CONNECTED_TO_SOCKET", "reverse", "PDU"),
            ("CONNECTED_TO_PDU", "reverse", "MACHINE")],
    "MCB": [("CONNECTED_TO_MCB", "reverse", "UPS"), ("CONNECTED_TO_UPS", "reverse", "SOCKET"),
            ("CONNECTED_TO_SOCKET", "reverse", "PDU"), ("CONNECTED_TO_PDU", "reverse", "MACHINE")],
    "DB": [("CONNECTED_TO_DB", "reverse", "MCB"), ("CONNECTED_TO_MCB", "reverse", "UPS"),
           ("CONNECTED_TO_UPS", "reverse", "SOCKET"), ("CONNECTED_TO_SOCKET", "reverse", "PDU"),
           ("CONNECTED_TO_PDU", "reverse", "MACHINE")],
    "POWER": [("POWERED_BY", "reverse", "MACHINE")],
}
TYPE_ORDER = ["MACHINE", "PERSON", "RAC", "PDU", "SOCKET", "UPS", "MCB", "DB", "POWER", "DEPARTMENT"]


# ============================================================ layout (presentation config)
DEFAULT_FLOOR = dict(
    width=ROOM_W, length=ROOM_D, grid_visible=False, grid_spacing=GRID, floor_color="#d9e0e8",
    grid_color="#9fb4d8", wall_visible=True,
    shape="rectangle", points=None, thickness=0.15, elevation=0.0, unit="ft",
    material="matte", opacity=1.0,
)
FLOOR_LIMITS = dict(width=(3.0, 200.0), length=(3.0, 200.0), grid_spacing=(0.1, 5.0),
                    thickness=(0.02, 2.0), elevation=(-2.0, 10.0), opacity=(0.2, 1.0))
FLOOR_MATERIALS = ("matte", "glossy", "metallic", "concrete", "epoxy")
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _floor_rect_points(w: float, l: float) -> list[list[float]]:
    hw, hl = w / 2.0, l / 2.0
    return [[-hw, -hl], [hw, -hl], [hw, hl], [-hw, hl]]


def _poly_area(pts: list[list[float]]) -> float:
    n = len(pts)
    if n < 3:
        return 0.0
    return abs(sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n)) * 0.5)


def _point_in_poly(x: float, z: float, pts: list[list[float]]) -> bool:
    inside = False
    n = len(pts)
    j = n - 1
    for i in range(n):
        xi, zi = pts[i]
        xj, zj = pts[j]
        if ((zi > z) != (zj > z)) and (x < (xj - xi) * (z - zi) / ((zj - zi) or 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def occupied_cells(x: float, z: float, w: float, d: float, gx: float, gz: float | None = None) -> list[tuple[int, int]]:
    """Return all integer grid cell coordinates ``(ix, iz)`` covered by a RAC footprint."""
    gz = gz if gz is not None else gx
    eps = 1e-6
    x0, z0, x1, z1 = x - w / 2.0 + eps, z - d / 2.0 + eps, x + w / 2.0 - eps, z + d / 2.0 - eps
    ix0, ix1 = math.floor(x0 / gx), math.floor(x1 / gx)
    iz0, iz1 = math.floor(z0 / gz), math.floor(z1 / gz)
    return [(ix, iz) for ix in range(ix0, ix1 + 1) for iz in range(iz0, iz1 + 1)]


def snap_to_grid(x: float, z: float, gx: float, gz: float | None = None) -> tuple[float, float]:
    """Snap coordinates strictly to the nearest grid point."""
    gz = gz if gz is not None else gx
    return round(round(x / gx) * gx, 4), round(round(z / gz) * gz, 4)


def _point_near_poly_edge(x: float, z: float, pts: list[list[float]], tol: float = 1e-4) -> bool:
    n = len(pts)
    for i in range(n):
        x1, z1 = pts[i]
        x2, z2 = pts[(i + 1) % n]
        dx, dz = x2 - x1, z2 - z1
        seg2 = dx * dx + dz * dz
        if seg2 < 1e-12:
            if math.hypot(x - x1, z - z1) <= tol:
                return True
            continue
        t = max(0.0, min(1.0, ((x - x1) * dx + (z - z1) * dz) / seg2))
        if math.hypot(x - (x1 + t * dx), z - (z1 + t * dz)) <= tol:
            return True
    return False


def _footprint_in_floor(x: float, z: float, w: float, d: float, fl: dict, tol: float = 1e-4) -> bool:
    """Verify all 4 corners of the RAC footprint fit inside the floor (rectangle or polygon)."""
    pts = fl.get("points")
    corners = [(x - w / 2, z - d / 2), (x + w / 2, z - d / 2), (x + w / 2, z + d / 2), (x - w / 2, z + d / 2)]
    if pts and len(pts) >= 3:
        return all(_point_in_poly(cx, cz, pts) or _point_near_poly_edge(cx, cz, pts, tol) for cx, cz in corners)
    hw, hl = float(fl["width"]) / 2.0 + tol, float(fl["length"]) / 2.0 + tol
    return all(abs(cx) <= hw and abs(cz) <= hl for cx, cz in corners)


class LayoutStore:
    """Where racks stand on the 3D floor + the floor's own configuration.

    This is *presentation* data kept apart from the inventory (``storage/layout.json``): the workbook does not
    record floor coordinates.  A RAC without a saved position is **unplaced** (``placed: false``): it is listed
    in the Digital Twin's *Unplaced RACs* and must be placed by the user - nothing is ever auto-placed.
    Resizing the floor never moves a rack; shrinking it below a placed rack is refused."""

    def __init__(self, storage_dir):
        self.path = Path(storage_dir) / "layout.json"
        self._lock = threading.Lock()

    def _read(self) -> dict:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return raw if isinstance(raw, dict) else {}
        except (FileNotFoundError, json.JSONDecodeError):
            return {}

    # ---- floor -------------------------------------------------------------------
    def floor(self) -> dict:
        saved = self._read().get("floor", {})
        out = dict(DEFAULT_FLOOR)
        for k in out:
            if k not in saved:
                continue
            if k == "points":
                if saved[k] is None or (isinstance(saved[k], list) and len(saved[k]) >= 3):
                    out[k] = saved[k]
            elif k in ("shape", "unit", "material"):
                if isinstance(saved[k], str):
                    out[k] = saved[k]
            elif type(saved[k]) is type(out[k]) or (isinstance(out[k], float) and isinstance(saved[k], int)):
                out[k] = saved[k]
        if abs(float(out.get("grid_spacing", GRID)) - 0.3048) < 1e-4 or abs(float(out.get("grid_spacing", GRID)) - 0.6) < 1e-4:
            out["grid_spacing"] = GRID
        pts = out.get("points") or _floor_rect_points(float(out["width"]), float(out["length"]))
        out["area_m2"] = round(_poly_area(pts), 4)
        out["area_sqft"] = round(out["area_m2"] / (0.6096 ** 2), 2)
        return out

    def validate_floor(self, cfg: dict, racks: dict | None = None) -> tuple[dict, list[str]]:
        cur = self.floor()
        cur.pop("area_m2", None)
        cur.pop("area_sqft", None)
        problems = []
        allowed = set(DEFAULT_FLOOR) | {"area_m2", "area_sqft"}
        unknown = [k for k in cfg if k not in allowed]
        if unknown:
            problems.append("Unknown floor setting(s): " + ", ".join(sorted(unknown)))
        for k, (lo, hi) in FLOOR_LIMITS.items():
            if k in cfg:
                try:
                    v = float(cfg[k])
                except (TypeError, ValueError):
                    problems.append(f"{k} must be a number.")
                    continue
                if not (math.isfinite(v) and lo <= v <= hi):
                    problems.append(f"{k} must be between {lo:g} and {hi:g}.")
                else:
                    cur[k] = round(v, 3)
        if "points" in cfg:
            raw_pts = cfg["points"]
            if raw_pts is None:
                cur["points"] = None
                if cur.get("shape") not in ("rectangle", "square"):
                    cur["shape"] = "rectangle"
            elif isinstance(raw_pts, list) and len(raw_pts) >= 3:
                try:
                    clean_pts = [[round(float(p[0]), 4), round(float(p[1]), 4)] for p in raw_pts]
                    if any(not (math.isfinite(x) and math.isfinite(z)) for x, z in clean_pts):
                        raise ValueError("non-finite")
                    if _poly_area(clean_pts) < 1.0:
                        problems.append("Floor polygon area must be at least 1 m².")
                    else:
                        cur["points"] = clean_pts
                        xs = [p[0] for p in clean_pts]
                        zs = [p[1] for p in clean_pts]
                        cur["width"] = round(max(xs) - min(xs), 3)
                        cur["length"] = round(max(zs) - min(zs), 3)
                        if "shape" not in cfg:
                            cur["shape"] = "polygon"
                except (IndexError, TypeError, ValueError):
                    problems.append("points must be a list of [x, z] coordinate pairs.")
            else:
                problems.append("points must be null or a list of at least 3 [x, z] points.")
        elif ("width" in cfg or "length" in cfg) and cur.get("points"):
            # If user explicitly sets width/length on a rectangle/square, clear custom points
            if cur.get("shape") in ("rectangle", "square"):
                cur["points"] = None
        if "shape" in cfg:
            if cfg["shape"] in ("rectangle", "square", "l_shape", "t_shape", "polygon"):
                cur["shape"] = cfg["shape"]
            else:
                problems.append("Invalid floor shape.")
        if "unit" in cfg:
            if cfg["unit"] in ("ft", "m"):
                cur["unit"] = cfg["unit"]
            else:
                problems.append("unit must be 'ft' or 'm'.")
        if "material" in cfg:
            if cfg["material"] in FLOOR_MATERIALS:
                cur["material"] = cfg["material"]
            else:
                problems.append("material must be one of: " + ", ".join(FLOOR_MATERIALS))
        for k in ("floor_color", "grid_color"):
            if k in cfg:
                if isinstance(cfg[k], str) and _HEX.match(cfg[k]):
                    cur[k] = cfg[k].lower()
                else:
                    problems.append(f"{k} must be a #RRGGBB colour.")
        for k in ("grid_visible", "wall_visible"):
            if k in cfg:
                if isinstance(cfg[k], bool):
                    cur[k] = cfg[k]
                else:
                    problems.append(f"{k} must be true or false.")
        pts = cur.get("points") or _floor_rect_points(float(cur["width"]), float(cur["length"]))
        cur["area_m2"] = round(_poly_area(pts), 4)
        cur["area_sqft"] = round(cur["area_m2"] / (0.6096 ** 2), 2)
        if not problems and racks:
            for rid, p in racks.items():
                if not p.get("placed", True):
                    continue
                if cur.get("points"):
                    if not _point_in_poly(float(p["x"]), float(p["z"]), cur["points"]):
                        problems.append(f"New floor boundary would leave rack {p.get('name', rid)} outside; move it first.")
                else:
                    w, d = (RACK_W, RACK_D) if int(p.get("rotation", 0)) % 180 == 0 else (RACK_D, RACK_W)
                    if abs(p["x"]) + w / 2 > cur["width"] / 2 + 1e-9 or abs(p["z"]) + d / 2 > cur["length"] / 2 + 1e-9:
                        problems.append(f"A floor of {cur['width']:g} x {cur['length']:g} m would leave rack {p.get('name', rid)} outside; "
                                        "move it first (no rack is ever moved automatically).")
        return cur, problems

    def save_floor(self, cfg: dict, known: list[str] | None = None) -> dict:
        placed = self.get(known or [])
        new, problems = self.validate_floor(cfg, placed)
        if problems:
            return dict(ok=False, problems=problems)
        with self._lock:
            raw = self._read()
            raw.setdefault("racks", {})
            raw["floor"] = new
            raw["version"] = 2
            self._write(raw)
        return dict(ok=True, problems=[], floor=new)

    def _write(self, raw):
        from .db import _atomic_write_json
        _atomic_write_json(self.path, raw)

    # ---- racks -------------------------------------------------------------------
    def get(self, rac_ids: list[str]) -> dict:
        saved = self._read().get("racks", {})
        out = {}
        for rid in rac_ids:
            s = saved.get(rid)
            if s and all(isinstance(s.get(k), (int, float)) for k in ("x", "z")):
                out[rid] = dict(x=float(s["x"]), z=float(s["z"]), rotation=int(s.get("rotation", 0)) % 360,
                                placed=bool(s.get("placed", True)), source="saved")
            else:                                   # never saved: the user has to place it
                out[rid] = dict(x=0.0, z=0.0, rotation=0, placed=False, source="unplaced")
        return out

    def validate(self, racks: dict, known: set[str], grid_override: tuple[float, float] | None = None,
                 require_aligned: bool = True, floor_override: dict | None = None) -> list[str]:
        problems = []
        boxes = []
        cell_map: dict[str, set[tuple[int, int]]] = {}
        fl = floor_override or self.floor()
        gx, gz = grid_override or (float(fl.get("grid_spacing", GRID)), float(fl.get("grid_spacing", GRID)))
        for rid, p in racks.items():
            if rid not in known:
                problems.append(f"Unknown RAC id {rid}.")
                continue
            try:
                x, z, rot = float(p["x"]), float(p["z"]), int(p.get("rotation", 0))
            except (KeyError, TypeError, ValueError):
                problems.append(f"{rid}: x, z and rotation must be numbers.")
                continue
            if not (math.isfinite(x) and math.isfinite(z)) or rot % 90:
                problems.append(f"{rid}: invalid position or rotation (multiple of 90 required).")
                continue
            w, d = (RACK_W, RACK_D) if rot % 180 == 0 else (RACK_D, RACK_W)
            if p.get("placed", True):
                sx, sz = snap_to_grid(x, z, gx, gz)
                if require_aligned and (abs(x - sx) > 0.015 or abs(z - sz) > 0.015):
                    problems.append(f"{rid}: position ({x:.3f}, {z:.3f}) is not aligned to grid ({gx:g} m).")
                    continue
                if not _footprint_in_floor(x, z, w, d, fl):
                    problems.append(
                        f"{rid}: outside the floor boundary "
                        f"(center=({x:.2f}, {z:.2f}), footprint x=[{x - w / 2:.2f}, {x + w / 2:.2f}] "
                        f"z=[{z - d / 2:.2f}, {z + d / 2:.2f}], floor {float(fl['width']):g}x{float(fl['length']):g} m)."
                    )
                boxes.append((rid, x - w / 2, z - d / 2, x + w / 2, z + d / 2))
                cell_map[rid] = set(occupied_cells(x, z, w, d, gx, gz))
        # overlaps against the racks already placed (saved) as well
        saved = self._read().get("racks", {})
        for rid, s in saved.items():
            if rid in racks or not s.get("placed", True) or rid not in known:
                continue
            rot = int(s.get("rotation", 0))
            w, d = (RACK_W, RACK_D) if rot % 180 == 0 else (RACK_D, RACK_W)
            sx, sz = float(s["x"]), float(s["z"])
            boxes.append((rid, sx - w / 2, sz - d / 2, sx + w / 2, sz + d / 2))
            cell_map[rid] = set(occupied_cells(sx, sz, w, d, gx, gz))
        for i, a in enumerate(boxes):
            for b in boxes[i + 1:]:
                if not (a[0] in racks or b[0] in racks):
                    continue
                if a[1] < b[3] and a[3] > b[1] and a[2] < b[4] and a[4] > b[2]:
                    problems.append(f"{a[0]} overlaps {b[0]}.")
                elif cell_map.get(a[0], set()) & cell_map.get(b[0], set()):
                    problems.append(f"{a[0]} shares grid cell(s) with {b[0]}.")
        return problems

    def save(self, racks: dict, known: set[str], grid_override: tuple[float, float] | None = None,
             auto_snap: bool = True, floor_override: dict | None = None) -> dict:
        fl = floor_override or self.floor()
        gx, gz = grid_override or (float(fl.get("grid_spacing", GRID)), float(fl.get("grid_spacing", GRID)))
        normalized = {}
        for rid, p in racks.items():
            q = dict(p)
            if auto_snap and q.get("placed", True) and "x" in q and "z" in q:
                sx, sz = snap_to_grid(float(q["x"]), float(q["z"]), gx, gz)
                q["x"], q["z"] = sx, sz
            normalized[rid] = q
        problems = self.validate(normalized, known, grid_override=(gx, gz), require_aligned=True, floor_override=fl)
        if problems:
            return dict(ok=False, problems=problems)
        with self._lock:
            raw = self._read()
            current = raw.setdefault("racks", {})
            for rid, p in normalized.items():
                current[rid] = dict(x=round(float(p["x"]), 4), z=round(float(p["z"]), 4),
                                    rotation=int(p.get("rotation", 0)) % 360, placed=bool(p.get("placed", True)))
            raw["version"] = 2
            self._write(raw)
        return dict(ok=True, problems=[], racks=normalized)

    def migrate_unaligned(self, known: set[str]) -> dict:
        """Safely snap any legacy unaligned RACs to the nearest free grid cell."""
        fl = self.floor()
        gx = float(fl.get("grid_spacing", GRID))
        cur = self.get(sorted(known))
        moved = {}
        for rid, p in cur.items():
            if not p.get("placed"):
                continue
            sx, sz = snap_to_grid(p["x"], p["z"], gx, gx)
            if abs(p["x"] - sx) > 0.015 or abs(p["z"] - sz) > 0.015:
                cand = dict(p, x=sx, z=sz)
                if not self.validate({rid: cand}, known):
                    moved[rid] = cand
        if moved:
            self.save(moved, known, auto_snap=False)
        return dict(migrated=list(moved))


# ============================================================ helpers on the graph
def parse_positions(positions) -> tuple[list[int], list[str]]:
    nums, bad = [], []
    for p in positions or []:
        m = _POS.match(str(p))
        (nums.append(int(m.group(1))) if m else bad.append(str(p)))
    return sorted(set(nums)), bad


def _segments(nums: list[int]) -> list[list[int]]:
    segs: list[list[int]] = []
    for n in nums:
        if segs and n == segs[-1][1] + 1:
            segs[-1][1] = n
        else:
            segs.append([n, n])
    return segs


def machines_of(ds, eid: str) -> list[str]:
    path = MACHINE_PATHS.get(ds.type(eid), [])
    return [eid] if ds.type(eid) == "MACHINE" else ds.walk(eid, path)


def pdu_ids_of(ds, machine_id: str) -> list[str]:
    """PDUs of a machine in workbook-column order (branch 1, then branch 2), no duplicates."""
    b = connections.branches(ds, machine_id)
    ordered = []
    for i in (1, 2):
        name = b[i].get("pdu")
        pid = connections.name_to_id(ds, "PDU", name) if name else None
        if pid and pid not in ordered:
            ordered.append(pid)
    graph = set(ds.walk(machine_id, [("CONNECTED_TO_PDU", "forward", "PDU")]))
    # the graph is authoritative for *which* PDUs; the workbook columns only give the order
    return [p for p in ordered if p in graph] + sorted(graph - set(ordered), key=natural_key)


def owners_of(ds, machine_id):
    return ds.walk(machine_id, [("ASSOCIATED_WITH", "reverse", "PERSON")])


def rac_of(ds, machine_id):
    r = ds.walk(machine_id, [("INSTALLED_IN", "forward", "RAC")])
    return r[0] if r else None


def power_summary(ds, machine_ids: list[str]) -> dict:
    """Sum of recorded power ratings with explicit included/excluded accounting (never 0 for 'unknown')."""
    inc, exc, total = [], [], 0.0
    for m in machine_ids:
        n = to_number(ds.records[m].get("power_watts"))
        if n is None:
            exc.append(dict(id=m, display=ds.display(m), reason="not recorded" if is_missing(ds.records[m].get("power_watts")) else "not numeric"))
        else:
            inc.append(m)
            total += n
    status = "unsupported" if not inc else ("complete" if not exc else "partial")
    return dict(value=(round(total, 4) if inc else None), unit="W", status=status, n_scope=len(machine_ids),
                n_included=len(inc), excluded=exc, note="Recorded power rating (nameplate), not measured consumption.")


def machine_ref(ds, mid: str) -> dict:
    rec = ds.records[mid]
    rid = rac_of(ds, mid)
    nums, _ = parse_positions(rec.get("positions"))
    return dict(id=mid, type="MACHINE", display=rec.get("machine_number") or mid, hostname=rec.get("hostname") or None,
                rac=(ds.ref(rid) if rid else None),
                u_range=(f"U{nums[0]}–U{nums[-1]}" if len(nums) > 1 else f"U{nums[0]}") if nums else None,
                owners=[dict(ds.ref(p)) for p in owners_of(ds, mid)],
                pdus=[ds.ref(p) for p in pdu_ids_of(ds, mid)],
                power_watts=to_number(rec.get("power_watts")), placed_in_3d=bool(nums and rid))


# ============================================================ power redundancy
_UPSTREAM = [("CONNECTED_TO_SOCKET", "SOCKET"), ("CONNECTED_TO_UPS", "UPS"), ("CONNECTED_TO_MCB", "MCB"), ("CONNECTED_TO_DB", "DB")]


def upstream_of_pdu(ds, pdu_id: str) -> dict:
    """The recorded upstream chain of a PDU, level by level: socket -> UPS -> MCB -> DB (ids)."""
    levels, frontier = {}, [pdu_id]
    for rel, target in _UPSTREAM:
        nxt = []
        for cur in frontier:
            nxt += ds.walk(cur, [(rel, "forward", target)])
        frontier = sorted(set(nxt), key=natural_key)
        levels[target.lower()] = frontier
    return levels


def power_info(ds, machine_id: str) -> dict:
    """Single / dual source and - for dual - whether the two feeds are genuinely independent.

    Two PDU connections do NOT by themselves mean redundancy: if both PDUs lead to the same UPS / MCB / DB
    the machine still has one upstream point of failure.  The graph's recorded upstream chain decides."""
    pdus = pdu_ids_of(ds, machine_id)
    mode = {0: "none", 1: "single"}.get(len(pdus), "dual" if len(pdus) == 2 else "multi")
    info = dict(mode=mode, pdu_ids=pdus, pdu_names=[ds.display(p) for p in pdus],
                redundancy=dict(status="n/a", shared=[], note=None), upstream={})
    chains = {p: upstream_of_pdu(ds, p) for p in pdus}
    for p, ch in chains.items():
        info["upstream"][p] = {lvl: [ds.display(i) for i in ids] for lvl, ids in ch.items()}
    if len(pdus) >= 2:
        shared, known = [], 0
        for lvl in ("socket", "ups", "mcb", "db"):
            sets = [set(chains[p][lvl]) for p in pdus]
            if all(sets):
                known += 1
            common = set.intersection(*sets) if sets else set()
            shared += [dict(level=lvl.upper(), id=i, display=ds.display(i)) for i in sorted(common, key=natural_key)]
        has_chain = [bool(chains[p]["ups"] or chains[p]["db"] or chains[p]["mcb"]) for p in pdus]
        if not all(has_chain):
            info["redundancy"] = dict(status="unknown", shared=[], note="Upstream power path is not recorded for every PDU, so independence cannot be confirmed.")
        elif shared:
            info["redundancy"] = dict(status="shared_upstream", shared=shared,
                                      note="Both feeds share upstream equipment: " + ", ".join(f"{x['level']} {x['display']}" for x in shared) + ".")
        else:
            info["redundancy"] = dict(status="independent", shared=[], note="The two feeds share no recorded upstream equipment.")
    elif pdus:
        info["redundancy"]["note"] = "Single feed - no redundancy."
    return info


# ============================================================ the scene
def build_scene(ds, layout: LayoutStore) -> dict:
    rac_ids = ds.ids_by_type["RAC"]
    lay = layout.get(rac_ids)
    racks, machines, pdus, cables, issues = [], [], [], [], []
    machines_in_rack: dict[str, list[str]] = {r: [] for r in rac_ids}
    sheet_to_rac = {ds.records[r].get("rac_name"): r for r in rac_ids}

    for mid in ds.ids_by_type["MACHINE"]:
        rec = ds.records[mid]
        rid = rac_of(ds, mid)
        nums, bad = parse_positions(rec.get("positions"))
        segs = _segments(nums)
        item = dict(id=mid, number=rec.get("machine_number") or mid, hostname=rec.get("hostname") or None,
                    rac_id=rid, segments=segs, u_size_recorded=rec.get("u_size"),
                    owner_ids=owners_of(ds, mid), owner_names=[ds.display(p) for p in owners_of(ds, mid)],
                    pdu_ids=pdu_ids_of(ds, mid), power_watts=to_number(rec.get("power_watts")),
                    placed=bool(segs and rid), power=power_info(ds, mid))
        reasons = []
        if not rid:
            reasons.append("no RAC recorded")
        if not segs:
            reasons.append("no rack position recorded")
        if bad:
            reasons.append("unreadable position(s): " + ", ".join(bad))
        if segs and rec.get("u_size") not in (None, "") and to_number(rec.get("u_size")) != len(nums):
            issues.append(dict(code="U_SIZE_MISMATCH", entity=mid, message=f"{item['number']}: U model says {rec.get('u_size')}U but {len(nums)} position(s) are recorded."))
        if reasons:
            item["not_drawn_reason"] = "; ".join(reasons)
        machines.append(item)
        if rid:
            machines_in_rack[rid].append(mid)

    # overlapping rack positions (two machines claiming the same U)
    for rid, ms in machines_in_rack.items():
        taken: dict[int, str] = {}
        for m in ms:
            for lo, hi in next(x for x in machines if x["id"] == m)["segments"]:
                for u in range(lo, hi + 1):
                    if u in taken and taken[u] != m:
                        issues.append(dict(code="U_OVERLAP", entity=m, message=f"U{u} in {ds.display(rid)} is recorded for both {ds.display(taken[u])} and {ds.display(m)}."))
                    taken[u] = m

    pdu_by_rack: dict[str, list[str]] = {r: [] for r in rac_ids}
    for pid in ds.ids_by_type["PDU"]:
        rec = ds.records[pid]
        home = sheet_to_rac.get(rec.get("source_sheet"))
        installed = ds.walk(pid, [("INSTALLED_IN", "forward", "RAC")])
        if home not in installed and installed:
            home = installed[0]
        connected = ds.walk(pid, [("CONNECTED_TO_PDU", "reverse", "MACHINE")])
        pdus.append(dict(id=pid, name=rec.get("pdu_name") or pid, rac_id=home, installed_rac_ids=installed,
                         machine_ids=connected, used_sockets=rec.get("used_sockets"),
                         total_sockets=rec.get("total_sockets")))
        if home:
            pdu_by_rack[home].append(pid)
    by_pdu = {p["id"]: p for p in pdus}

    seen = set()
    for m in machines:
        if not m["placed"]:
            continue
        for branch, pid in enumerate(m["pdu_ids"], start=1):
            key = (m["id"], pid)
            if key in seen or pid not in by_pdu or not by_pdu[pid]["rac_id"]:
                continue                     # one cable per recorded machine->PDU relationship
            seen.add(key)
            cables.append(dict(id=f"cable:{m['id']}>{pid}", machine_id=m["id"], pdu_id=pid, branch=branch,
                               cross_rack=(by_pdu[pid]["rac_id"] != m["rac_id"]), power_mode=m["power"]["mode"],
                               redundancy=m["power"]["redundancy"]["status"],
                               upstream=m["power"]["upstream"].get(pid, {})))

    for rid in rac_ids:
        rec = ds.records[rid]
        total_u = to_number(rec.get("total_u")) or config.DEFAULT_RACK_U
        racks.append(dict(id=rid, name=rec.get("rac_name") or rid, total_u=int(total_u),
                          used_u=ds.value(rid, "computed_used_u"), remaining_u=ds.value(rid, "computed_remaining_u"),
                          layout=lay[rid], sheet=rec.get("source_sheet"),
                          machine_ids=machines_in_rack[rid],
                          pdu_ids=sorted(pdu_by_rack[rid], key=lambda p: natural_key(p))))
    fl = layout.floor()
    unplaced = [dict(id=r["id"], name=r["name"], total_u=r["total_u"], machine_count=len(r["machine_ids"]), used_u=r["used_u"])
                for r in racks if not r["layout"]["placed"]]
    scene = dict(data_version=ds.version, floor=fl, unplaced=unplaced,
                 room=dict(w=fl["width"], d=fl["length"], grid=fl["grid_spacing"], grid_visible=fl["grid_visible"],
                           floor_color=fl["floor_color"], grid_color=fl["grid_color"], wall_visible=fl["wall_visible"]),
                 dims=dict(rack_w=RACK_W, rack_d=RACK_D, u_height=U_HEIGHT, base=RACK_BASE),
                 racks=racks, machines=machines, pdus=pdus, cables=cables, issues=issues)
    scene["mapping"] = mapping(ds, scene)
    return scene


def mapping(ds, scene) -> dict:
    objs = []
    for r in scene["racks"]:
        objs.append(dict(object_id=f"rack:{r['id']}", entity_id=r["id"], type="RAC", display=r["name"], status="mapped"))
    for m in scene["machines"]:
        if m["placed"]:
            objs.append(dict(object_id=f"machine:{m['id']}", entity_id=m["id"], type="MACHINE", display=m["number"], status="mapped"))
    for p in scene["pdus"]:
        if p["rac_id"]:
            objs.append(dict(object_id=f"pdu:{p['id']}", entity_id=p["id"], type="PDU", display=p["name"], status="mapped"))
    for c in scene["cables"]:
        objs.append(dict(object_id=c["id"], entity_id=c["machine_id"], type="CABLE", display=f"{ds.display(c['machine_id'])} → {ds.display(c['pdu_id'])}", status="mapped",
                         related=[c["machine_id"], c["pdu_id"]]))
    unmapped = [dict(entity_id=m["id"], type="MACHINE", display=m["number"], reason=m.get("not_drawn_reason", "unknown"))
                for m in scene["machines"] if not m["placed"]]
    unmapped += [dict(entity_id=p["id"], type="PDU", display=p["name"], reason="not installed in any recorded RAC")
                 for p in scene["pdus"] if not p["rac_id"]]
    return dict(objects=objs, unmapped_entities=unmapped,
                counts=dict(objects=len(objs), unmapped=len(unmapped)))


# ============================================================ associated machines / entity summary
def entity_machines(ds, eid: str, access: Access) -> dict | None:
    if not ds.has(eid):
        return None
    etype = ds.type(eid)
    ids = machines_of(ds, eid)
    ms = [machine_ref(ds, m) for m in ids]
    by_rac: dict[str, dict] = {}
    for m in ms:
        key = m["rac"]["id"] if m["rac"] else "—"
        slot = by_rac.setdefault(key, dict(rac=m["rac"], machines=0, ids=[]))
        slot["machines"] += 1
        slot["ids"].append(m["id"])
    summary = dict(power=power_summary(ds, ids), machine_count=len(ids), rac_count=len([k for k in by_rac if k != "—"]))
    if etype == "RAC":
        rec = ds.records[eid]
        summary["capacity"] = dict(total_u=rec.get("total_u"), used_u=ds.value(eid, "computed_used_u"),
                                   remaining_u=ds.value(eid, "computed_remaining_u"), utilisation_pct=ds.value(eid, "utilization_pct"),
                                   pdus=[ds.ref(p) for p in ds.walk(eid, [("INSTALLED_IN", "reverse", "PDU")])])
    if etype == "PDU":
        rec = ds.records[eid]
        summary["sockets"] = dict(linked=rec.get("used_sockets"), total=rec.get("total_sockets"),
                                  note=None if rec.get("total_sockets") is not None else "Total sockets are not recorded for this PDU.")
        summary["rac"] = [ds.ref(r) for r in ds.walk(eid, [("INSTALLED_IN", "forward", "RAC")])]
    if etype == "PERSON":
        same = [ds.ref(p) for p in ds.ids_by_type["PERSON"] if p != eid and alnum_key(ds.display(p)) == alnum_key(ds.display(eid))]
        if same:
            summary["possible_duplicates"] = same
    rec = _public_record(ds, eid, access)
    return dict(entity=dict(ds.ref(eid), record=rec), machines=ms, by_rac=sorted(by_rac.values(), key=lambda x: (x["rac"] or {}).get("display", "~")),
                summary=summary, highlight=dict(
                    machine_ids=ids,
                    pdu_ids=_highlight_pdus(ds, eid, etype, ms),
                    rac_ids=sorted({m["rac"]["id"] for m in ms if m["rac"]}, key=natural_key)))


def _highlight_pdus(ds, eid, etype, ms) -> list[str]:
    if etype == "PDU":
        return [eid]                                   # only the selected strip, not every PDU its machines also use
    if etype == "RAC":
        return sorted(ds.walk(eid, [("INSTALLED_IN", "reverse", "PDU")]), key=natural_key)
    return sorted({x["id"] for m in ms for x in m["pdus"]}, key=natural_key)


def department_machines(ds, dept: str, access: Access) -> dict:
    people = [p for p in ds.ids_by_type["PERSON"] if norm_text(ds.records[p].get("department")) == norm_text(dept)]
    ids = sorted({m for p in people for m in ds.walk(p, [("ASSOCIATED_WITH", "forward", "MACHINE")])}, key=natural_key)
    ms = [machine_ref(ds, m) for m in ids]
    return dict(entity=dict(id=f"dept:{dept}", type="DEPARTMENT", display=dept, record=dict(department=dept, people=[ds.ref(p) for p in people])),
                machines=ms, by_rac=[], summary=dict(power=power_summary(ds, ids), machine_count=len(ids), people_count=len(people)),
                highlight=dict(machine_ids=ids, pdu_ids=sorted({x["id"] for m in ms for x in m["pdus"]}, key=natural_key),
                               rac_ids=sorted({m["rac"]["id"] for m in ms if m["rac"]}, key=natural_key)))


def _public_record(ds, eid, access):
    return dict(ds.records[eid])


# ============================================================ universal search
_index_cache: dict = {}


_NOISE_FIELDS = {"source_sheet", "id"}
_EMAIL_RE = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+", re.I)
_PHONE_RE = re.compile(r"\+?\d[\d\s\-().]{5,}\d")
_PHONE_FIELD_HINTS = ("mobile", "phone", "contact", "whatsapp", "tel")


def _tel_key(text) -> str:
    """Canonical phone key: the last 10 digits (drops +91 / 0 prefixes, spaces, dashes, brackets); '' if too short."""
    d = re.sub(r"\D", "", str(text))
    return ("tel:" + d[-10:]) if len(d) >= 7 else ""


def _is_phone_field(name: str) -> bool:
    return any(h in name for h in _PHONE_FIELD_HINTS)


def _search_index(ds, contacts: bool):
    """Every populated attribute of every entity (contact fields included) - including attributes
    that only exist because a workbook column was added later.  Numeric attributes match exactly only."""
    key = (ds.version, contacts)
    if key in _index_cache:
        return _index_cache[key]
    rows = []
    for etype, meta in config.ENTITY_FILES.items():
        if etype == "POWER":
            continue
        fields = [f for f in ds.field_order[etype] if f not in _NOISE_FIELDS]
        for eid in ds.ids_by_type[etype]:
            for f in ["id"] + fields:
                v = eid if f == "id" else ds.records[eid].get(f)
                if is_missing(v):
                    continue
                exact_only = config.FIELD_META.get(f, {}).get("type") == "number" or isinstance(v, (int, float))
                for s_ in (v if isinstance(v, list) else [v]):
                    rows.append((etype, eid, f, str(s_), norm_text(s_), alnum_key(s_), exact_only))
                    if "@" in str(s_):                     # a cell may hold several addresses: each one is searchable on its own
                        for tok in _EMAIL_RE.findall(str(s_)):
                            rows.append((etype, eid, f, str(s_), norm_text(tok), alnum_key(tok), False))
                    if f != "id" and not exact_only and _is_phone_field(f):
                        for num in _PHONE_RE.findall(str(s_)) or [str(s_)]:
                            k = _tel_key(num)
                            if k:
                                rows.append((etype, eid, f, str(s_), k, "", True))
    depts = sorted({ds.records[p].get("department") for p in ds.ids_by_type["PERSON"] if not is_missing(ds.records[p].get("department"))})
    for d in depts:
        rows.append(("DEPARTMENT", f"dept:{d}", "department", d, norm_text(d), alnum_key(d), False))
    _index_cache.clear()
    _index_cache[key] = rows
    return rows


def search(ds, q: str, access: Access, limit: int = 30, entity_type: str | None = None) -> dict:
    q = (q or "").strip()
    out = dict(query=q, results=[], total=0, truncated=False)
    if not q:
        return out
    if "@" in q:                                           # tolerate "mailto:", angle brackets and stray spaces
        q = re.sub(r"(?i)^mailto:", "", q).strip(" <>\t")
        q = re.sub(r"\s+(?=[@.])|(?<=[@.])\s+", "", q)
    nq, aq = norm_text(q), alnum_key(q)
    qtel = _tel_key(q) if re.fullmatch(r"\+?[\d\s\-().]+", q) else ""
    best: dict[str, tuple] = {}
    for etype, eid, field, raw, nv, av, exact_only in _search_index(ds, access.contacts):
        if entity_type and etype != entity_type:
            continue
        if nv.startswith("tel:"):                          # phone-number keys only ever match a phone-like query
            if not (qtel and nv == qtel):
                continue
            tier = 1
            cur = best.get(eid)
            if cur is None or tier < cur[0]:
                best[eid] = (tier, etype, field, raw)
            continue
        if field == "id" and nv == nq:
            tier = 0
        elif nv == nq:
            tier = 1
        elif aq and av == aq:
            tier = 2
        elif exact_only:
            continue
        elif nv.startswith(nq):
            tier = 3
        elif nq in nv:
            tier = 4
        elif aq and len(aq) >= 2 and aq in av:
            tier = 5
        else:
            continue
        cur = best.get(eid)
        if cur is None or tier < cur[0]:
            best[eid] = (tier, etype, field, raw)
    ranked = sorted(best.items(), key=lambda kv: (kv[1][0], (TYPE_ORDER.index(kv[1][1]) if kv[1][1] in TYPE_ORDER else len(TYPE_ORDER)), natural_key(kv[0])))
    out["total"] = len(ranked)
    out["truncated"] = len(ranked) > limit
    name_counts: dict[str, int] = {}
    for p in ds.ids_by_type["PERSON"]:
        k = alnum_key(ds.display(p))
        name_counts[k] = name_counts.get(k, 0) + 1
    for eid, (tier, etype, field, raw) in ranked[:limit]:
        out["results"].append(_result(ds, eid, etype, tier, field, raw, name_counts))
    return out


def _result(ds, eid, etype, tier, field, raw, name_counts):
    if etype == "DEPARTMENT":
        dept = eid[5:]
        n = len([p for p in ds.ids_by_type["PERSON"] if norm_text(ds.records[p].get("department")) == norm_text(dept)])
        return dict(id=eid, type=etype, display=dept, subtitle=f"Department · {n} people", match=dict(field=field, value=raw, tier=tier),
                    machine_count=len(department_machines(ds, dept, Access())["machines"]), duplicate_name=False)
    rec = ds.records[eid]
    mids = machines_of(ds, eid)
    n_machines = len(mids) if etype != "MACHINE" else 1
    sub = []
    dup = False
    if etype == "MACHINE":
        r = rac_of(ds, eid)
        sub = [x for x in [rec.get("hostname"), ds.display(r) if r else None, rec.get("ip_address")] if x]
    elif etype == "PERSON":
        dup = name_counts.get(alnum_key(ds.display(eid)), 0) > 1
        sub = [x for x in [rec.get("department"), rec.get("source_sheet"), eid if dup else None] if x]
        if dup:
            sub.append("another record has the same name")
    elif etype == "RAC":
        sub = [f"{n_machines} machines"]
    elif etype in ("PDU", "SOCKET", "UPS", "MCB", "DB"):
        sub = [rec.get("source_sheet")] if rec.get("source_sheet") else []
    racs = sorted({rac_of(ds, m) for m in mids if rac_of(ds, m)}, key=natural_key)
    related = dict(machines=[dict(id=m, display=ds.display(m)) for m in mids[:6]],
                   racs=[dict(id=r, display=ds.display(r)) for r in racs[:6]])
    if etype == "PERSON" and rec.get("department"):
        related["department"] = rec["department"]
    if etype == "MACHINE":
        related["owners"] = [dict(id=p, display=ds.display(p)) for p in owners_of(ds, eid)]
    out = dict(id=eid, type=etype, display=ds.display(eid), subtitle=" · ".join(str(s) for s in sub if s),
               match=dict(field=field, label=config.FIELD_META.get(field, {}).get("label", field.replace("_", " ")), value=raw, tier=tier),
               machine_count=n_machines, duplicate_name=dup, related=related)
    if etype == "PERSON":
        out["person"] = person_profile(ds, eid, mids)
    return out


def person_profile(ds, pid: str, mids: list[str] | None = None) -> dict:
    """Everything recorded about one person, walked along the real relationships
    (Person -> Machines -> RAC / PDUs), not by text matching."""
    rec = ds.records[pid]
    mids = machines_of(ds, pid) if mids is None else mids
    machines = []
    for m in mids:
        mr, r = ds.records[m], rac_of(ds, m)
        machines.append(dict(
            id=m, display=ds.display(m), machine_number=mr.get("machine_number"), machine_name=mr.get("machine_name"),
            hostname=mr.get("hostname"), ip_address=mr.get("ip_address"), model=mr.get("machine_model"),
            positions=mr.get("positions"), asset_status=mr.get("asset_status"),
            rac=dict(id=r, display=ds.display(r)) if r else None,
            pdus=[dict(id=x, display=ds.display(x)) for x in pdu_ids_of(ds, m)]))
    racs = sorted({x["rac"]["id"]: x["rac"] for x in machines if x["rac"]}.values(), key=lambda r: natural_key(r["id"]))
    return dict(id=pid, name=rec.get("name"), department=rec.get("department"), email=rec.get("email"),
                mobile_no=rec.get("mobile_no"), alternate_contact=rec.get("alternate_contact"),
                machines=machines, racs=list(racs))


# ============================================================ machine detail (the information panel)
MACHINE_FIELD_ORDER = ["machine_number", "hostname", "machine_name", "machine_model", "u_model", "nodes", "os",
                       "ip_address", "cpu_model", "cpu_freq_mhz", "memory_in_gb", "storage_in_tb", "gpu_model",
                       "gpu_details", "network_port_opened", "asset_status"]
POWER_FIELD_ORDER = ["power_watts", "power_source"]
PERSON_FIELD_ORDER = ["name", "department", "mobile_no", "email", "alternate_contact"]


def _field(ds_rec, name, access, editable=True):
    meta = config.FIELD_META.get(name, {})
    raw = ds_rec.get(name)
    value = raw
    display = value
    if meta.get("type") == "number" and to_number(raw) is not None:
        display = clean_number(to_number(raw))
    return dict(name=name, label=meta.get("label", name), unit=meta.get("unit"), value=value, display=display,
                type=meta.get("type", "text"),
                restricted=False, editable=editable, missing=is_missing(raw),
                note=meta.get("note"))


def machine_detail(ds, mid: str, access: Access, can_edit: bool) -> dict | None:
    if mid not in ds.records or ds.type(mid) != "MACHINE":
        return None
    rec = ds.records[mid]
    rid = rac_of(ds, mid)
    nums, bad = parse_positions(rec.get("positions"))
    br = connections.branches(ds, mid)
    pdus = pdu_ids_of(ds, mid)

    def bname(i, key):
        return br[i].get(key) or None

    owners = []
    for pid in owners_of(ds, mid):
        prec = ds.records[pid]
        dups = [ds.ref(p) | dict(source_sheet=ds.records[p].get("source_sheet"))
                for p in ds.ids_by_type["PERSON"] if p != pid and alnum_key(ds.display(p)) == alnum_key(ds.display(pid))]
        owners.append(dict(ref=ds.ref(pid), source_sheet=prec.get("source_sheet"),
                           fields=[_field(prec, f, access, can_edit) for f in PERSON_FIELD_ORDER],
                           machine_count=len(ds.walk(pid, [("ASSOCIATED_WITH", "forward", "MACHINE")])),
                           possible_duplicates=dups))
    chain = []
    for i in (1, 2):
        if any(br[i].values()):
            chain.append(dict(branch=i, **{k: br[i].get(k) for k in ("pdu", "socket", "ups", "mcb", "db")},
                              pdu_id=connections.name_to_id(ds, "PDU", br[i].get("pdu")) if br[i].get("pdu") else None))
    power_rec = ds.walk(mid, [("POWERED_BY", "forward", "POWER")])
    return dict(
        data_version=ds.version, id=mid, display=rec.get("machine_number") or mid,
        rac=ds.ref(rid) if rid else None, positions=rec.get("positions") or [], u_numbers=nums, unreadable_positions=bad,
        u_size=rec.get("u_size"), power_record=(ds.ref(power_rec[0]) if power_rec else None),
        machine=[_field(rec, f, access, can_edit) for f in MACHINE_FIELD_ORDER],
        placement=dict(rac=(ds.ref(rid) if rid else None), rac_editable=False, positions_editable=False,
                       u_size=rec.get("u_size"), u_size_note="Derived from the 'U model' text; machine size is not the same as the rack's total U."),
        owners=owners,
        power=dict(fields=[_field(rec, f, access, can_edit) for f in POWER_FIELD_ORDER],
                   pdu_1=dict(value=bname(1, "pdu"), id=connections.name_to_id(ds, "PDU", bname(1, "pdu")) if bname(1, "pdu") else None, editable=can_edit),
                   pdu_2=dict(value=bname(2, "pdu"), id=connections.name_to_id(ds, "PDU", bname(2, "pdu")) if bname(2, "pdu") else None, editable=can_edit),
                   socket_1=dict(value=bname(1, "socket"), editable=can_edit),
                   socket_2=dict(value=bname(2, "socket"), editable=can_edit),
                   chain=chain, graph_pdus=[ds.ref(p) for p in pdus],
                   label_note="Power values are recorded/rated figures, not measured electricity consumption."),
        options=dict(
            pdus=[dict(id=p, name=ds.records[p]["pdu_name"], rac=ds.records[p].get("source_sheet")) for p in ds.ids_by_type["PDU"]],
            sockets=[dict(id=s, name=ds.records[s]["socket_name"], rac=ds.records[s].get("source_sheet")) for s in ds.ids_by_type["SOCKET"]]),
        capabilities=dict(can_edit=can_edit, contacts_visible=access.contacts))
