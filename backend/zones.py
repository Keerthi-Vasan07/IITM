"""Interactive floor zoning, geometry calculations, tile grids and shared wall deduplication.

Coordinate system:
  - Internal storage & 3D scene coordinates are in **metres** (X = width/east, Z = length/south, Y = up).
  - Floor dimensions and tile sizes in the zoning UI are expressed in **feet**.
  - Default tile size: **2 ft × 2 ft** (4 sq ft per tile).

Tile calculation:
  - For rectangles and arbitrary polygons, we clip each tile cell against the zone polygon using
    Sutherland-Hodgman polygon clipping.
  - A cell whose clipped area is ≥ 99.5% of a full tile area is counted as a **full tile**.
  - A cell whose clipped area is between 1% and 99.5% of a full tile area is counted as a **partial tile**.
  - Cells outside the polygon are never counted.
"""
from __future__ import annotations

import math
import re
from typing import Iterable

FEET_TO_M = 0.6096
M_TO_FEET = 1.0 / FEET_TO_M
DEFAULT_TILE_FT = 1.0
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")

DEFAULT_ZONE_STYLE = dict(
    tile_w_ft=DEFAULT_TILE_FT,
    tile_l_ft=DEFAULT_TILE_FT,
    grid_visible=True,
    grid_color="#2f6fed",
    grid_opacity=0.65,
    fill_color="#2f6fed",
    fill_opacity=0.10,
    wall_visible=True,
    wall_height=0.9,       # metres — low partition wall so RACs & machines stay clearly visible
    wall_thickness=0.08,   # metres
    wall_color="#64748b",
)

ZONE_PALETTE = [
    "#2f6fed",
    "#0e9f6e",
    "#e8890c",
    "#7e3af2",
    "#e02424",
    "#0694a2",
    "#c27803",
    "#d61f69",
]


# ------------------------------------------------------------------ polygon geometry helpers
def _clean_points(points: Iterable) -> list[list[float]]:
    out: list[list[float]] = []
    for p in points:
        if isinstance(p, dict):
            x, z = float(p["x"]), float(p["z"])
        else:
            x, z = float(p[0]), float(p[1])
        if not (math.isfinite(x) and math.isfinite(z)):
            raise ValueError("Polygon coordinates must be finite numbers.")
        if not out or math.hypot(x - out[-1][0], z - out[-1][1]) > 1e-4:
            out.append([round(x, 4), round(z, 4)])
    # Strip duplicate closing vertex if present
    if len(out) > 2 and math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) < 1e-3:
        out.pop()
    return out


def signed_area(pts: list[list[float]]) -> float:
    """Signed area (m²) using the Shoelace formula."""
    n = len(pts)
    if n < 3:
        return 0.0
    s = 0.0
    for i in range(n):
        x1, z1 = pts[i]
        x2, z2 = pts[(i + 1) % n]
        s += x1 * z2 - x2 * z1
    return 0.5 * s


def polygon_area(pts: list[list[float]]) -> float:
    return abs(signed_area(pts))


def polygon_centroid(pts: list[list[float]]) -> list[float]:
    n = len(pts)
    if n == 0:
        return [0.0, 0.0]
    a2 = signed_area(pts) * 2.0
    if abs(a2) < 1e-9:
        return [
            round(sum(p[0] for p in pts) / n, 4),
            round(sum(p[1] for p in pts) / n, 4),
        ]
    cx = cz = 0.0
    for i in range(n):
        x1, z1 = pts[i]
        x2, z2 = pts[(i + 1) % n]
        cross = x1 * z2 - x2 * z1
        cx += (x1 + x2) * cross
        cz += (z1 + z2) * cross
    return [round(cx / (3.0 * a2), 4), round(cz / (3.0 * a2), 4)]


def polygon_bbox(pts: list[list[float]]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in pts]
    zs = [p[1] for p in pts]
    return min(xs), min(zs), max(xs), max(zs)


def point_in_polygon(x: float, z: float, pts: list[list[float]]) -> bool:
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


def _segments_intersect(a1: list[float], a2: list[float], b1: list[float], b2: list[float]) -> bool:
    def ccw(p1, p2, p3):
        return (p3[1] - p1[1]) * (p2[0] - p1[0]) > (p2[1] - p1[1]) * (p3[0] - p1[0])
    # Exclude pure touching at shared vertices/edges
    def on_seg(p, q, r):
        return (min(p[0], r[0]) - 1e-6 <= q[0] <= max(p[0], r[0]) + 1e-6 and
                min(p[1], r[1]) - 1e-6 <= q[1] <= max(p[1], r[1]) + 1e-6 and
                abs((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])) < 1e-5)
    if on_seg(a1, b1, a2) or on_seg(a1, b2, a2) or on_seg(b1, a1, b2) or on_seg(b1, a2, b2):
        return False
    return (ccw(a1, b1, b2) != ccw(a2, b1, b2)) and (ccw(a1, a2, b1) != ccw(a1, a2, b2))


def polygons_overlap(pts_a: list[list[float]], pts_b: list[list[float]]) -> bool:
    """Return True if two polygons have positive-area overlap (touching edges are allowed)."""
    ax0, az0, ax1, az1 = polygon_bbox(pts_a)
    bx0, bz0, bx1, bz1 = polygon_bbox(pts_b)
    if ax1 <= bx0 + 1e-4 or bx1 <= ax0 + 1e-4 or az1 <= bz0 + 1e-4 or bz1 <= az0 + 1e-4:
        return False
    # Check if any interior point / edge midpoint of A is strictly inside B or vice versa
    def strictly_inside(x, z, poly):
        # Nudge slightly off edges? point_in_polygon on centroid + inset vertices works cleanly
        return point_in_polygon(x, z, poly)

    ca, cb = polygon_centroid(pts_a), polygon_centroid(pts_b)
    if strictly_inside(ca[0], ca[1], pts_b) or strictly_inside(cb[0], cb[1], pts_a):
        return True
    for i in range(len(pts_a)):
        a1, a2 = pts_a[i], pts_a[(i + 1) % len(pts_a)]
        for j in range(len(pts_b)):
            b1, b2 = pts_b[j], pts_b[(j + 1) % len(pts_b)]
            if _segments_intersect(a1, a2, b1, b2):
                return True
    # Also check slightly inset vertices toward centroid
    for pts, other, c in ((pts_a, pts_b, ca), (pts_b, pts_a, cb)):
        for p in pts:
            ix = p[0] + (c[0] - p[0]) * 0.02
            iz = p[1] + (c[1] - p[1]) * 0.02
            if point_in_polygon(ix, iz, other):
                return True
    return False


def validate_zone_placement(pts: list[list[float]], floor_cfg: dict | None, other_zones: list[dict]) -> str | None:
    """Return an error string if ``pts`` falls outside the floor or overlaps another zone."""
    if floor_cfg:
        fpts = floor_cfg.get("points")
        if fpts and len(fpts) >= 3:
            for x, z in pts:
                # Allow points on or inside boundary
                if not point_in_polygon(x, z, fpts) and not any(math.hypot(x - fx, z - fz) < 1e-3 for fx, fz in fpts):
                    return "Zone must stay inside the floor boundary."
        else:
            hw = float(floor_cfg.get("width", 20.0)) / 2.0 + 1e-3
            hl = float(floor_cfg.get("length", 15.0)) / 2.0 + 1e-3
            for x, z in pts:
                if abs(x) > hw or abs(z) > hl:
                    return "Zone must stay inside the floor boundary."
    for oz in other_zones:
        opts = oz.get("points") or []
        if len(opts) >= 3 and polygons_overlap(pts, opts):
            return f"Zone overlaps existing zone '{oz.get('name', oz.get('id'))}'."
    return None


def _ensure_ccw(pts: list[list[float]]) -> list[list[float]]:
    return list(reversed(pts)) if signed_area(pts) < 0 else list(pts)


def _clip_polygon_halfplane(subject: list[list[float]], x0: float, z0: float, nx: float, nz: float) -> list[list[float]]:
    """Sutherland-Hodgman clip against half-plane (p - p0) · n >= 0."""
    if not subject:
        return []
    out: list[list[float]] = []

    def side(p):
        return (p[0] - x0) * nx + (p[1] - z0) * nz

    prev = subject[-1]
    sp = side(prev)
    for cur in subject:
        sc = side(cur)
        if sc >= -1e-9:
            if sp < -1e-9:
                t = sp / ((sp - sc) or 1e-12)
                out.append([prev[0] + t * (cur[0] - prev[0]), prev[1] + t * (cur[1] - prev[1])])
            out.append(cur)
        elif sp >= -1e-9:
            t = sp / ((sp - sc) or 1e-12)
            out.append([prev[0] + t * (cur[0] - prev[0]), prev[1] + t * (cur[1] - prev[1])])
        prev, sp = cur, sc
    return out


def clip_rect_to_polygon(rx0: float, rz0: float, rx1: float, rz1: float, poly: list[list[float]]) -> list[list[float]]:
    """Clip an axis-aligned tile cell [rx0,rx1] x [rz0,rz1] against a convex/simple polygon."""
    pts = _ensure_ccw(poly)
    out = list(pts)
    # Intersect polygon against the 4 half-planes of the rectangle.
    out = _clip_polygon_halfplane(out, rx0, rz0, 1.0, 0.0)   # x >= rx0
    out = _clip_polygon_halfplane(out, rx1, rz0, -1.0, 0.0)  # x <= rx1
    out = _clip_polygon_halfplane(out, rx0, rz0, 0.0, 1.0)   # z >= rz0
    out = _clip_polygon_halfplane(out, rx0, rz1, 0.0, -1.0)  # z <= rz1
    return out


def calculate_tiles(pts: list[list[float]], tile_w_ft: float = DEFAULT_TILE_FT, tile_l_ft: float = DEFAULT_TILE_FT) -> dict:
    """Compute real-world area, dimensions, and accurate full / partial tile counts for a zone polygon."""
    if len(pts) < 3:
        return dict(
            width_m=0.0, length_m=0.0, area_m2=0.0,
            width_ft=0.0, length_ft=0.0, area_sqft=0.0,
            tile_w_ft=tile_w_ft, tile_l_ft=tile_l_ft, tile_area_sqft=round(tile_w_ft * tile_l_ft, 4),
            full_tiles=0, partial_tiles=0, total_tiles=0, theoretical_tiles=0.0,
        )

    minx, minz, maxx, maxz = polygon_bbox(pts)
    w_m = max(0.0, maxx - minx)
    l_m = max(0.0, maxz - minz)
    area_m2 = polygon_area(pts)

    w_ft = w_m * M_TO_FEET
    l_ft = l_m * M_TO_FEET
    area_sqft = area_m2 * (M_TO_FEET ** 2)
    tw_m = tile_w_ft * FEET_TO_M
    tl_m = tile_l_ft * FEET_TO_M
    tile_area_m2 = tw_m * tl_m
    tile_area_sqft = tile_w_ft * tile_l_ft

    nx = max(1, math.ceil((w_m - 1e-6) / tw_m))
    nz = max(1, math.ceil((l_m - 1e-6) / tl_m))

    # Guard against absurdly fine custom tile sizes on huge rooms
    if nx * nz > 25000:
        theoretical = area_sqft / tile_area_sqft if tile_area_sqft > 0 else 0.0
        return dict(
            width_m=round(w_m, 4), length_m=round(l_m, 4), area_m2=round(area_m2, 4),
            width_ft=round(w_ft, 2), length_ft=round(l_ft, 2), area_sqft=round(area_sqft, 2),
            tile_w_ft=round(tile_w_ft, 3), tile_l_ft=round(tile_l_ft, 3),
            tile_area_sqft=round(tile_area_sqft, 4),
            full_tiles=int(math.floor(theoretical + 1e-6)),
            partial_tiles=0 if abs(theoretical - round(theoretical)) < 1e-3 else 1,
            total_tiles=int(math.ceil(theoretical - 1e-6)),
            theoretical_tiles=round(theoretical, 2),
        )

    is_rect = len(pts) == 4 and abs(area_m2 - w_m * l_m) <= 1e-3 * max(1.0, area_m2)
    full = 0
    partial = 0
    if is_rect:
        full_x = int(math.floor((w_m + 1e-5) / tw_m))
        full_z = int(math.floor((l_m + 1e-5) / tl_m))
        rem_x = (w_m - full_x * tw_m) > 1e-3
        rem_z = (l_m - full_z * tl_m) > 1e-3
        full = full_x * full_z
        partial = (full_z if rem_x else 0) + (full_x if rem_z else 0) + (1 if (rem_x and rem_z) else 0)
    else:
        for ix in range(nx):
            rx0 = minx + ix * tw_m
            rx1 = rx0 + tw_m
            for iz in range(nz):
                rz0 = minz + iz * tl_m
                rz1 = rz0 + tl_m
                clipped = clip_rect_to_polygon(rx0, rz0, rx1, rz1, pts)
                ca = polygon_area(clipped)
                ratio = ca / tile_area_m2 if tile_area_m2 > 0 else 0.0
                if ratio >= 0.995:
                    full += 1
                elif ratio >= 0.01:
                    partial += 1

    return dict(
        width_m=round(w_m, 4),
        length_m=round(l_m, 4),
        area_m2=round(area_m2, 4),
        width_ft=round(w_ft, 2),
        length_ft=round(l_ft, 2),
        area_sqft=round(area_sqft, 2),
        tile_w_ft=round(tile_w_ft, 3),
        tile_l_ft=round(tile_l_ft, 3),
        tile_area_sqft=round(tile_area_sqft, 4),
        full_tiles=full,
        partial_tiles=partial,
        total_tiles=full + partial,
        theoretical_tiles=round(area_sqft / tile_area_sqft, 2) if tile_area_sqft > 0 else 0.0,
    )


def scale_polygon_to_dimensions(pts: list[list[float]], width_ft: float | None = None, length_ft: float | None = None) -> list[list[float]]:
    """Scale a polygon around its centroid to match requested real-world dimensions in feet."""
    if len(pts) < 3:
        return pts
    minx, minz, maxx, maxz = polygon_bbox(pts)
    cur_w = max(1e-4, maxx - minx)
    cur_l = max(1e-4, maxz - minz)
    cx, cz = polygon_centroid(pts)
    sx = (float(width_ft) * FEET_TO_M / cur_w) if width_ft is not None else 1.0
    sz = (float(length_ft) * FEET_TO_M / cur_l) if length_ft is not None else 1.0
    return [[round(cx + (p[0] - cx) * sx, 4), round(cz + (p[1] - cz) * sz, 4)] for p in pts]


def deduplicate_walls(zones: list[dict]) -> list[dict]:
    """Build a deduplicated list of partition wall segments across all visible zones.

    Shared edges between adjacent zones are emitted only once.
    """
    seen: set[tuple] = set()
    walls: list[dict] = []
    for z in zones:
        if not z.get("wall_visible", True):
            continue
        pts = z.get("points") or []
        n = len(pts)
        for i in range(n):
            a = pts[i]
            b = pts[(i + 1) % n]
            ax, az = round(float(a[0]), 2), round(float(a[1]), 2)
            bx, bz = round(float(b[0]), 2), round(float(b[1]), 2)
            if math.hypot(bx - ax, bz - az) < 1e-3:
                continue
            key = tuple(sorted([(ax, az), (bx, bz)]))
            if key in seen:
                continue
            seen.add(key)
            walls.append(
                dict(
                    id=f"wall_{len(walls) + 1}",
                    zone_id=z["id"],
                    start=[a[0], a[1]],
                    end=[b[0], b[1]],
                    length_m=round(math.hypot(b[0] - a[0], b[1] - a[1]), 4),
                    height=float(z.get("wall_height", 0.9)),
                    thickness=float(z.get("wall_thickness", 0.08)),
                    color=z.get("wall_color", "#64748b"),
                )
            )
    return walls


def normalize_zone(raw: dict, zid: str, default_name: str, color_idx: int = 0) -> dict:
    """Validate and enrich a zone record with freshly computed geometry & tile metrics."""
    pts = _clean_points(raw.get("points") or [])
    if len(pts) < 3:
        raise ValueError("A zone needs at least 3 distinct boundary points.")
    if polygon_area(pts) < 0.05:
        raise ValueError("Zone area is too small (must be at least 0.05 m²).")

    name = str(raw.get("name") or default_name).strip() or default_name
    tile_w = float(raw.get("tile_w_ft", DEFAULT_TILE_FT))
    tile_l = float(raw.get("tile_l_ft", DEFAULT_TILE_FT))
    if not (math.isfinite(tile_w) and 0.25 <= tile_w <= 50.0 and math.isfinite(tile_l) and 0.25 <= tile_l <= 50.0):
        raise ValueError("Tile width and length must be between 0.25 and 50 feet.")

    wall_h = float(raw.get("wall_height", DEFAULT_ZONE_STYLE["wall_height"]))
    wall_t = float(raw.get("wall_thickness", DEFAULT_ZONE_STYLE["wall_thickness"]))
    if not (0.05 <= wall_h <= 10.0):
        raise ValueError("Wall height must be between 0.05 and 10 metres.")
    if not (0.01 <= wall_t <= 1.0):
        raise ValueError("Wall thickness must be between 0.01 and 1.0 metres.")

    fill_color = str(raw.get("fill_color") or ZONE_PALETTE[color_idx % len(ZONE_PALETTE)])
    grid_color = str(raw.get("grid_color") or fill_color)
    wall_color = str(raw.get("wall_color") or DEFAULT_ZONE_STYLE["wall_color"])
    for c in (fill_color, grid_color, wall_color):
        if not _HEX.match(c):
            raise ValueError(f"Invalid colour '{c}'; expected #RRGGBB.")

    metrics = calculate_tiles(pts, tile_w, tile_l)
    return dict(
        id=zid,
        name=name,
        points=pts,
        centroid=polygon_centroid(pts),
        tile_w_ft=metrics["tile_w_ft"],
        tile_l_ft=metrics["tile_l_ft"],
        grid_visible=bool(raw.get("grid_visible", True)),
        grid_color=grid_color.lower(),
        grid_opacity=max(0.0, min(1.0, float(raw.get("grid_opacity", 0.65)))),
        fill_color=fill_color.lower(),
        fill_opacity=max(0.0, min(0.8, float(raw.get("fill_opacity", 0.12)))),
        wall_visible=bool(raw.get("wall_visible", True)),
        wall_height=round(wall_h, 3),
        wall_thickness=round(wall_t, 3),
        wall_color=wall_color.lower(),
        rac_ids=list(dict.fromkeys(str(x) for x in (raw.get("rac_ids") or []))),
        metrics=metrics,
    )


def build_zones_payload(db) -> dict:
    """Return all zones enriched with live tile metrics plus deduplicated wall segments (zone + custom)."""
    raw_zones = db.list_zones()
    zones = []
    for z in raw_zones:
        z = dict(z)
        z["metrics"] = calculate_tiles(z.get("points") or [], float(z.get("tile_w_ft", DEFAULT_TILE_FT)), float(z.get("tile_l_ft", DEFAULT_TILE_FT)))
        zones.append(z)
    zone_walls = deduplicate_walls(zones)
    custom_walls = db.list_custom_walls() if hasattr(db, "list_custom_walls") else []
    # Deduplicate custom walls against zone walls so shared edges are never doubled.
    seen = set()
    for w in zone_walls:
        a = (round(float(w["start"][0]), 2), round(float(w["start"][1]), 2))
        b = (round(float(w["end"][0]), 2), round(float(w["end"][1]), 2))
        seen.add(tuple(sorted([a, b])))
    all_walls = list(zone_walls)
    for w in custom_walls:
        a = (round(float(w["start"][0]), 2), round(float(w["start"][1]), 2))
        b = (round(float(w["end"][0]), 2), round(float(w["end"][1]), 2))
        if math.hypot(b[0] - a[0], b[1] - a[1]) < 1e-3:
            continue
        key = tuple(sorted([a, b]))
        if key not in seen:
            seen.add(key)
            all_walls.append(dict(w, custom=True, length_m=round(math.hypot(b[0] - a[0], b[1] - a[1]), 4)))
    return dict(zones=zones, walls=all_walls, custom_walls=custom_walls, default_tile_ft=DEFAULT_TILE_FT)


def detect_containing_zone(x: float, z: float, zones: list[dict]) -> tuple[dict | None, list[dict]]:
    """Identify the zone containing world-space point ``(x, z)``.

    Returns ``(zone, matches)``:
      - Exactly 1 match: ``(matching_zone, [matching_zone])``
      - 0 matches: ``(None, [])``
      - 2+ matches (overlapping zones / ambiguous): ``(None, matches)`` — never picks randomly.
    """
    matches = []
    for zone in zones:
        pts = zone.get("points") or []
        if len(pts) >= 3 and point_in_polygon(float(x), float(z), pts):
            matches.append(zone)
    if len(matches) == 1:
        return matches[0], matches
    return None, matches
