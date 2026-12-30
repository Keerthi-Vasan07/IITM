"""Real 3D geometry export of the Digital Twin: Wavefront OBJ (+MTL +texture, zipped) and binary STL.

The meshes are generated from the *same scene data* the browser renders (``twin.build_scene``) using the
same dimensions as ``frontend/src/twin/geometry.ts`` - racks (frame, base, top, panels, rails), machines (one
box per recorded rack-unit segment), vertical PDU strips, optional power cables and the floor slab.  Nothing is
a screenshot: every part is a closed triangle mesh in real-world metres, scaled on export.

Axes: the Digital Twin is Y-up (Three.js).  OBJ keeps Y-up (metres by default).  STL is written Z-up in
millimetres by default, the convention of slicers (x, y, z)_stl = (x, -z, y)_twin, a pure rotation.
"""
from __future__ import annotations

import io
import math
import re
import struct
import zipfile
from dataclasses import dataclass, field

import numpy as np

from . import twin

UH, BASE = twin.U_HEIGHT, twin.RACK_BASE
MACH_W, MACH_D = 0.48, 0.60
RACK_W, RACK_D = twin.RACK_W, twin.RACK_D
PDU = dict(w=0.045, d=0.045, h=1.6, y0=0.2, x=0.255, z0=-0.3475, pitch=0.05, perSide=3)
UNITS = {"m": 1.0, "cm": 100.0, "mm": 1000.0, "in": 39.3700787}
MATERIALS = {                       # name -> (Kd rgb, Ns, description)
    "rack_frame": ((0.09, 0.10, 0.11), "Rack frame, posts and plinth"),
    "rack_panel": ((0.12, 0.13, 0.15), "Rack side / rear panels"),
    "rail": ((0.55, 0.56, 0.59), "Mounting rails"),
    "machine": ((0.22, 0.25, 0.30), "Installed equipment"),
    "pdu": ((0.15, 0.40, 0.90), "Vertical PDU strips"),
    "cable_1": ((0.18, 0.44, 0.93), "Power cable, PDU column 1"),
    "cable_2": ((1.00, 0.55, 0.10), "Power cable, PDU column 2"),
    "floor": ((0.85, 0.88, 0.91), "Floor slab (grid texture)"),
    "partition_wall": ((0.39, 0.45, 0.55), "Zone partition walls"),
}
MAX_PARTS = 60000


@dataclass
class Part:
    name: str
    material: str
    verts: np.ndarray                 # (n,3) twin coordinates, metres, Y-up
    faces: np.ndarray                 # (m,3) int
    uv: np.ndarray | None = None
    group: str = ""                   # rack / floor id, for per-group STL export


@dataclass
class Model:
    parts: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    def add(self, p: Part):
        if len(self.parts) >= MAX_PARTS:
            raise ValueError("Model too large to export.")
        self.parts.append(p)


# ------------------------------------------------------------------ primitives
_CUBE_V = np.array([[-.5, -.5, -.5], [.5, -.5, -.5], [.5, .5, -.5], [-.5, .5, -.5],
                    [-.5, -.5, .5], [.5, -.5, .5], [.5, .5, .5], [-.5, .5, .5]], float)
# outward-facing (counter-clockwise seen from outside) triangles
_CUBE_F = np.array([[0, 3, 2], [0, 2, 1], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4],
                    [3, 7, 6], [3, 6, 2], [0, 4, 7], [0, 7, 3], [1, 2, 6], [1, 6, 5]])


def box(center, size):
    v = _CUBE_V * np.array(size, float) + np.array(center, float)
    return v, _CUBE_F.copy()


def prism(p0, p1, r=0.004):
    """Closed square-section bar between two points (used for cables)."""
    p0, p1 = np.array(p0, float), np.array(p1, float)
    d = p1 - p0
    L = np.linalg.norm(d)
    if L < 1e-9:
        return None
    d /= L
    ref = np.array([0, 1, 0]) if abs(d[1]) < 0.9 else np.array([1, 0, 0])
    a = np.cross(d, ref)
    a /= np.linalg.norm(a)
    b = np.cross(d, a)
    ring = [(-a - b), (a - b), (a + b), (-a + b)]
    v = np.array([p0 + r * q for q in ring] + [p1 + r * q for q in ring])
    f = [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7]]
    for i in range(4):
        j = (i + 1) % 4
        f += [[i, j, 4 + j], [i, 4 + j, 4 + i]]
    f = np.array(f)
    # make winding outward (volume positive)
    if _volume(v, f) < 0:
        f = f[:, ::-1]
    return v, f


def _volume(v, f):
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)


def rack_height(total_u):
    return max(2.0, BASE + total_u * UH + 0.06)


def _to_world(v, layout):
    r = math.radians(layout["rotation"])
    c, s = math.cos(r), math.sin(r)
    out = v.copy()
    out[:, 0] = layout["x"] + v[:, 0] * c + v[:, 2] * s
    out[:, 2] = layout["z"] - v[:, 0] * s + v[:, 2] * c
    return out


def pdu_slot(i):
    per = PDU["perSide"]
    if i < 0 or i >= per * 2:
        return None
    side = -1 if i % 2 == 0 else 1
    k = i // 2
    return dict(side=side, center=[side * PDU["x"], PDU["y0"] + PDU["h"] / 2, PDU["z0"] - PDU["pitch"] * k])


def cable_points(mcenter, msize, slot, branch):
    dy = 0.012 if branch == 1 else -0.012
    y = mcenter[1] + max(-msize[1] / 2 + 0.008, min(msize[1] / 2 - 0.008, dy))
    rear = -MACH_D / 2
    inlet = [slot["side"] * (0.07 if branch == 1 else 0.12), y, rear]
    lo, hi = PDU["y0"] + 0.04, PDU["y0"] + PDU["h"] - 0.04
    tap = [slot["side"] * (PDU["x"] - PDU["w"] / 2), min(hi, max(lo, y)), slot["center"][2]]
    return [inlet, [inlet[0], y - 0.02, rear - 0.045], [inlet[0] + slot["side"] * 0.05, y - 0.07, rear - 0.125],
            [tap[0] - slot["side"] * 0.035, y - 0.03, tap[2] - 0.05], [tap[0] - slot["side"] * 0.012, y - 0.004, tap[2]], tap]


# ------------------------------------------------------------------ model building
def _rack_parts(model, rack, scene, machines, opts, print_mode=False):
    L = rack["layout"]
    h = rack_height(rack["total_u"])
    g = rack["name"]

    def add(name, mat, center, size):
        v, f = box(center, size)
        model.add(Part(f"{g}_{name}", mat, _to_world(v, L), f, group=g))

    for i, (a, b) in enumerate([(-1, -1), (1, -1), (-1, 1), (1, 1)]):
        add(f"post{i + 1}", "rack_frame", [a * (RACK_W / 2 - 0.015), h / 2, b * (RACK_D / 2 - 0.015)], [0.03, h, 0.03])
    add("top", "rack_frame", [0, h - 0.01, 0], [RACK_W, 0.02, RACK_D])
    add("base", "rack_frame", [0, 0.04, 0], [RACK_W, 0.06, RACK_D])
    add("rear_panel", "rack_panel", [0, h / 2, -RACK_D / 2 + 0.004], [RACK_W, h, 0.008])
    for s in (-1, 1):
        add(f"side_{'l' if s < 0 else 'r'}", "rack_panel", [s * (RACK_W / 2 - 0.004), h / 2, 0], [0.008, h, RACK_D])
        add(f"rail_{'l' if s < 0 else 'r'}", "rail", [s * 0.255, h / 2, RACK_D / 2 - 0.03], [0.02, h - 0.1, 0.01])
    boxes = {}
    if opts["machines"] or opts["cables"]:
        for m in machines:
            if m["rac_id"] != rack["id"] or not m["placed"]:
                continue
            lo, hi = m["segments"][0][0], m["segments"][-1][1]
            for k, (slo, shi) in enumerate(m["segments"]):
                n = shi - slo + 1
                c = [0, BASE + (slo - 1 + n / 2) * UH, 0]
                sz = [MACH_W, n * UH - 0.004, MACH_D]
                if opts["machines"] and print_mode:       # mounting tabs fuse each machine to the rack rails
                    for sd in (-1, 1):
                        tc = [sd * 0.2275, c[1], (MACH_D / 2 + RACK_D / 2 - 0.03 + 0.005) / 2]
                        v, f = box(tc, [0.055, max(0.01, sz[1] * 0.6), (RACK_D / 2 - 0.03 + 0.005) - MACH_D / 2 + 0.002])
                        model.add(Part(f"{g}_mount_tab", "rail", _to_world(v, L), f, group=g))
                if opts["machines"]:
                    v, f = box(c, sz)
                    model.add(Part(f"{g}_{re.sub(r'[^A-Za-z0-9_-]', '_', str(m['number']))}" + (f"_{k + 1}" if k else ""),
                                   "machine", _to_world(v, L), f, group=g))
                if k == 0:
                    boxes[m["id"]] = (c, sz)
    drawn = {}
    for i, pid in enumerate(rack["pdu_ids"]):
        slot = pdu_slot(i)
        if not slot:
            model.warnings.append(f"{g}: more than {PDU['perSide'] * 2} PDUs - only the first {PDU['perSide'] * 2} are modelled.")
            break
        drawn[pid] = slot
        if opts["pdus"]:
            pname = next((p["name"] for p in scene["pdus"] if p["id"] == pid), pid)
            v, f = box(slot["center"], [PDU["w"], PDU["h"], PDU["d"]])
            model.add(Part(f"{g}_PDU_{re.sub(r'[^A-Za-z0-9_-]', '_', str(pname))}", "pdu", _to_world(v, L), f, group=g))
            if print_mode:                                    # bracket from the strip to the side panel
                v, f = box([slot["side"] * 0.2865, slot["center"][1], slot["center"][2]], [0.019, 0.06, PDU["d"]])
                model.add(Part(f"{g}_pdu_tab", "rail", _to_world(v, L), f, group=g))
    if opts["cables"]:
        for cab in scene["cables"]:
            if cab["pdu_id"] in drawn and cab["machine_id"] in boxes and not cab["cross_rack"]:
                mc, ms = boxes[cab["machine_id"]]
                pts = cable_points(mc, ms, drawn[cab["pdu_id"]], cab["branch"])
                for j in range(len(pts) - 1):
                    pr = prism(pts[j], pts[j + 1], 0.004)
                    if pr:
                        model.add(Part(f"{g}_cable_{cab['machine_id']}_{cab['pdu_id']}_{j}", f"cable_{1 if cab['branch'] == 1 else 2}",
                                       _to_world(pr[0], L), pr[1], group=g))


def _floor_part(model, floor, print_mode=False):
    elev = float(floor.get("elevation", 0.0))
    t = float(floor.get("thickness", 0.05))
    top = elev + (0.02 if print_mode else 0.0)   # print: raised so rack plinths are embedded (one fused body)
    pts = floor.get("points")
    if pts and len(pts) >= 3:
        try:
            import trimesh
            from shapely.geometry import Polygon
            poly = Polygon([(float(p[0]), -float(p[1])) for p in pts])
            if not poly.is_valid:
                poly = poly.buffer(0)
            mesh = trimesh.creation.extrude_polygon(poly, height=t)
            verts = np.asarray(mesh.vertices, float)
            # Rotate Z-up extrusion -> Y-up twin coords: (x, y_poly, z_h) -> (x, top - t + z_h, -y_poly)
            tw_v = np.stack([verts[:, 0], top - t + verts[:, 2], -verts[:, 1]], axis=1)
            faces = np.asarray(mesh.faces, int)
            model.add(Part("floor", "floor", tw_v, faces, group="floor"))
            return
        except Exception:
            pass
    w, d = floor["width"], floor["length"]
    v, f = box([0, top - t / 2.0, 0], [w, t, d])
    uv = np.stack([(v[:, 0] + w / 2) / w * (w / floor["grid_spacing"]), (v[:, 2] + d / 2) / d * (d / floor["grid_spacing"])], axis=1)
    model.add(Part("floor", "floor", v, f, uv=uv, group="floor"))


def _wall_parts(model, walls):
    """Add deduplicated zone partition wall segments to the exported 3D geometry."""
    for w in walls or []:
        sx, sz = float(w["start"][0]), float(w["start"][1])
        ex, ez = float(w["end"][0]), float(w["end"][1])
        dx, dz = ex - sx, ez - sz
        length = math.hypot(dx, dz)
        if length < 1e-3:
            continue
        height = float(w.get("height", 0.9))
        thickness = float(w.get("thickness", 0.08))
        cx, cz = (sx + ex) / 2.0, (sz + ez) / 2.0
        angle = math.atan2(-dz, dx)
        c, s = math.cos(angle), math.sin(angle)
        v, f = box([0, height / 2.0, 0], [length, height, thickness])
        rot_v = v.copy()
        rot_v[:, 0] = cx + v[:, 0] * c + v[:, 2] * s
        rot_v[:, 2] = cz - v[:, 0] * s + v[:, 2] * c
        model.add(Part(f"zone_wall_{w.get('id', 'seg')}", "partition_wall", rot_v, f, group="zones"))


def build_model(scene, layout, rac_ids=None, include=None, print_mode=False) -> Model:
    opts = dict(machines=True, pdus=True, cables=False, floor=True, zones=True)
    opts.update(include or {})
    model = Model()
    racks = [r for r in scene["racks"] if (rac_ids is None or r["id"] in rac_ids)]
    if rac_ids is not None:
        missing = set(rac_ids) - {r["id"] for r in scene["racks"]}
        if missing:
            raise KeyError(", ".join(sorted(missing)))
    placed = [r for r in racks if r["layout"]["placed"]]
    skipped = [r["name"] for r in racks if not r["layout"]["placed"]]
    if rac_ids is not None:                       # a single / selected RAC exports at its own origin when not placed
        for r in racks:
            if not r["layout"]["placed"]:
                r = dict(r, layout=dict(x=0.0, z=0.0, rotation=0, placed=True))
                placed.append(r)
        skipped = []
    if skipped:
        model.warnings.append("Unplaced RACs are not part of the arena export: " + ", ".join(skipped))
    if rac_ids is not None and len(rac_ids) >= 1 and len(placed) > 1:
        pass
    for r in placed:
        _rack_parts(model, r, scene, scene["machines"], opts, print_mode)
    if opts["floor"] and rac_ids is None:
        _floor_part(model, scene["floor"], print_mode)
    if opts.get("zones", True) and rac_ids is None and scene.get("walls"):
        _wall_parts(model, scene["walls"])
    return model


def fuse(model: Model, per_group=False) -> Model:
    """Boolean-union overlapping solids into watertight shells (Manifold engine) for 3D printing."""
    import trimesh
    out = Model(warnings=list(model.warnings))
    buckets: dict = {}
    for p in model.parts:
        buckets.setdefault(p.group if per_group else "all", []).append(p)
    for key, parts in buckets.items():
        ms = [trimesh.Trimesh(vertices=p.verts, faces=p.faces, process=True) for p in parts]
        try:
            u = trimesh.boolean.union(ms, engine="manifold")
        except Exception as exc:                                  # noqa: BLE001
            out.warnings.append(f"Boolean union failed ({type(exc).__name__}); exported as separate solids.")
            for p in parts:
                out.add(p)
            continue
        out.add(Part(f"fused_{key}", "machine", np.asarray(u.vertices, float), np.asarray(u.faces, int), group=key))
    return out


# ------------------------------------------------------------------ transforms & checks
def _transform(parts, unit, scale, zup):
    k = UNITS[unit] * scale
    out = []
    for p in parts:
        v = p.verts * k
        if zup:
            v = np.stack([v[:, 0], -v[:, 2], v[:, 1]], axis=1)     # (x, y, z)_stl = (x, -z, y)_twin : proper rotation
        out.append((p, v))
    return out


def analyse(model: Model, unit: str, scale: float, for_print: bool) -> dict:
    """Checks on the exported solids (closed? consistently wound? intersecting? too thin/large for printing)."""
    import trimesh
    notes, non_closed = [], []
    meshes = []
    for p in model.parts:
        m = trimesh.Trimesh(vertices=p.verts, faces=p.faces, process=False)
        meshes.append((p, m))
        if not (m.is_watertight and m.is_winding_consistent and m.volume > 0):
            non_closed.append(p.name)
    k_mm = 1000.0 * scale
    thin = sorted({p.name for p, m in meshes if min(m.extents) * k_mm < 0.8})
    # AABB intersection between solids of different racks/parts (printing: overlapping solids need a union)
    overlaps = 0
    bounds = [m.bounds for _, m in meshes]
    for i in range(len(bounds)):
        for j in range(i + 1, len(bounds)):
            if meshes[i][0].material == "floor" or meshes[j][0].material == "floor":
                continue
            a, b = bounds[i], bounds[j]
            if np.all(a[1] - 1e-6 > b[0]) and np.all(b[1] - 1e-6 > a[0]):
                overlaps += 1
            if overlaps > 5000:
                break
    allv = np.vstack([p.verts for p in model.parts]) if model.parts else np.zeros((1, 3))
    ext = (allv.max(axis=0) - allv.min(axis=0))
    ext_mm = ext * k_mm
    try:
        bodies = int(sum(len(m.split(only_watertight=False)) for _, m in meshes)) if len(meshes) < 60 else None
    except ImportError:
        bodies = len(meshes) if meshes else 0
    rep = dict(parts=len(model.parts), bodies=bodies, triangles=int(sum(len(p.faces) for p in model.parts)),
               watertight=not non_closed, non_manifold_parts=non_closed[:20],
               extents_m=[round(float(x), 4) for x in ext], extents_exported=[round(float(x) * UNITS[unit] * scale, 3) for x in ext],
               unit=unit, scale=scale, intersecting_part_pairs=int(overlaps), thin_parts=thin[:20])
    if non_closed:
        notes.append(f"{len(non_closed)} part(s) are not closed manifolds: " + ", ".join(non_closed[:5]))
    if for_print:
        if overlaps and not any(p.name.startswith("fused_") for p in model.parts):
            notes.append(f"{overlaps} pair(s) of solids overlap or touch (e.g. PDUs against rack posts). Slicers merge them; "
                         "boolean-union the parts first for a single clean shell.")
        if thin:
            notes.append(f"{len(thin)} part(s) are thinner than 0.8 mm at this scale (side/rear panels, rails, cables) and may not print: "
                         + ", ".join(thin[:4]) + ". Increase the scale or leave them out.")
        if max(ext_mm) > 250:
            notes.append(f"The model is {max(ext_mm):.0f} mm in its largest dimension - larger than a typical 220-250 mm print bed. "
                         "Reduce the scale (e.g. 0.1 = 1:10) or export one rack at a time.")
        if any(p.name.startswith("fused_") for p in model.parts):
            notes.append("Solids were boolean-fused into watertight shells; small mounting tabs join each machine to the rack rails "
                         "(print supports, not part of the viewer model).")
        else:
            notes.append("Machines are separate solids inside the rack: they are loose bodies unless fused with the frame in the slicer.")
    rep["warnings"] = model.warnings + notes
    return rep


# ------------------------------------------------------------------ writers
def _floor_texture(spacing: float) -> bytes:
    from PIL import Image, ImageDraw
    n = 256
    im = Image.new("RGB", (n, n), (217, 224, 232))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, n - 1, n - 1], outline=(159, 180, 216), width=2)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def write_obj(model: Model, unit="m", scale=1.0, name="digital_twin") -> dict[str, bytes]:
    """OBJ + MTL + floor texture.  Returns {filename: bytes}."""
    lines = [f"# IITM Infrastructure Digital Twin - {name}", f"# units: {unit}, scale {scale}, Y-up, right-handed",
             f"mtllib {name}.mtl"]
    items = _transform(model.parts, unit, scale, zup=False)
    vi = 1
    uvi = 1
    for p, v in items:
        lines.append(f"o {p.name}")
        for x, y, z in v:
            lines.append(f"v {x:.6f} {y:.6f} {z:.6f}")
        has_uv = p.uv is not None
        if has_uv:
            for u, w in p.uv:
                lines.append(f"vt {u:.6f} {w:.6f}")
        lines.append(f"usemtl {p.material}")
        for a, b, c in p.faces:
            if has_uv:
                lines.append(f"f {a + vi}/{a + uvi} {b + vi}/{b + uvi} {c + vi}/{c + uvi}")
            else:
                lines.append(f"f {a + vi} {b + vi} {c + vi}")
        vi += len(v)
        if has_uv:
            uvi += len(p.uv)
    used = sorted({p.material for p in model.parts})
    mtl = ["# Materials for " + name]
    for m in used:
        kd, desc = MATERIALS[m]
        mtl += [f"newmtl {m}", f"# {desc}", f"Ka 0.1 0.1 0.1", f"Kd {kd[0]:.3f} {kd[1]:.3f} {kd[2]:.3f}", "Ks 0.3 0.3 0.3", "Ns 30", "d 1.0", "illum 2"]
        if m == "floor":
            mtl.append("map_Kd floor_grid.png")
        mtl.append("")
    files = {f"{name}.obj": "\n".join(lines).encode(), f"{name}.mtl": "\n".join(mtl).encode()}
    if "floor" in used:
        files["floor_grid.png"] = _floor_texture(1.0)
    return files


def write_stl(model: Model, unit="mm", scale=1.0, name="digital_twin") -> bytes:
    """One binary STL (Z-up) containing every part."""
    items = _transform(model.parts, unit, scale, zup=True)
    tris = []
    for p, v in items:
        for a, b, c in p.faces:
            tris.append((v[a], v[b], v[c]))
    out = io.BytesIO()
    header = f"IITM Digital Twin {name} unit={unit} scale={scale} Z-up".encode()[:80].ljust(80, b" ")
    out.write(header)
    out.write(struct.pack("<I", len(tris)))
    for a, b, c in tris:
        n = np.cross(b - a, c - a)
        ln = np.linalg.norm(n)
        n = n / ln if ln > 0 else n
        out.write(struct.pack("<12fH", *n, *a, *b, *c, 0))
    return out.getvalue()


def export(scene, layout, fmt="obj", scope="arena", rac_ids=None, unit=None, scale=1.0, include=None, split=False, fuse_solids=True) -> dict:
    fmt = (fmt or "obj").lower()
    if fmt not in ("obj", "stl"):
        raise ValueError("format must be obj or stl")
    unit = unit or ("m" if fmt == "obj" else "mm")
    if unit not in UNITS:
        raise ValueError("unit must be one of " + ", ".join(UNITS))
    scale = float(scale)
    if not (math.isfinite(scale) and 0.0001 <= scale <= 1000):
        raise ValueError("scale must be between 0.0001 and 1000")
    if scope in ("rac", "selection") and not rac_ids:
        raise ValueError("choose at least one RAC")
    sel = None if scope == "arena" else list(rac_ids)
    inc = dict(include or {})
    if fmt == "stl":
        inc.setdefault("cables", False)
        inc["cables"] = False            # cables are < 1 mm bars at print scale: never part of a print model
    model = build_model(scene, layout, sel, inc, print_mode=(fmt == "stl" and fuse_solids))
    if not model.parts:
        raise ValueError("Nothing to export: place at least one RAC on the floor first.")
    fused = False
    if fmt == "stl" and fuse_solids:
        model = fuse(model, per_group=split)
        fused = True
    rep = analyse(model, unit, scale, for_print=(fmt == "stl"))
    rep["fused"] = fused
    label = "arena" if scope == "arena" else "_".join(re.sub(r"[^A-Za-z0-9-]", "", next((r["name"] for r in scene["racks"] if r["id"] == i), i)) for i in sel)[:60]
    name = f"iitm_twin_{label}"
    readme = (f"IITM Infrastructure Digital Twin export\nscope: {scope}\nformat: {fmt.upper()}\nunit: {unit} (scale factor {scale})\n"
              f"axes: {'Z-up (slicer convention)' if fmt == 'stl' else 'Y-up (Blender: import with Y-forward/Z-up conversion off)'}\n"
              f"parts: {rep['parts']}  triangles: {rep['triangles']}\nextents ({unit}): {rep['extents_exported']}\n"
              + ("\nWarnings:\n" + "\n".join("- " + w for w in rep["warnings"]) if rep["warnings"] else "\nNo warnings.\n"))
    if fmt == "obj":
        files = write_obj(model, unit, scale, name)
        files["README.txt"] = readme.encode()
        return dict(filename=f"{name}_obj.zip", mimetype="application/zip", data=_zip(files), report=rep)
    if split:
        files = {}
        groups = {}
        for p in model.parts:
            groups.setdefault(p.group, []).append(p)
        for g, parts in groups.items():
            sub = Model(parts=parts)
            files[f"{name}_{re.sub(r'[^A-Za-z0-9-]', '', g)}.stl"] = write_stl(sub, unit, scale, g)
        files["README.txt"] = readme.encode()
        return dict(filename=f"{name}_stl_parts.zip", mimetype="application/zip", data=_zip(files), report=rep)
    return dict(filename=f"{name}.stl", mimetype="model/stl", data=write_stl(model, unit, scale, name), report=rep)


def _zip(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in files.items():
            z.writestr(n, b)
    return buf.getvalue()
