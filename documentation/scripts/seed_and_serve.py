"""Start an isolated demo instance of IITM Infrastructure Intelligence on port 5055
for capturing real, realistic user manual screenshots without mutating production data."""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from backend.app import create_app


def main():
    tmp = Path(tempfile.mkdtemp(prefix="iitm_manual_demo_"))
    data_dir = tmp / "data"
    storage_dir = tmp / "storage"
    shutil.copytree(ROOT / "data", data_dir)
    storage_dir.mkdir()
    missing_wb = tmp / "NO_WORKBOOK.xlsx"

    app = create_app(data_dir=data_dir, storage_dir=storage_dir, workbook_path=missing_wb, watch=False)
    c = app.test_client()

    # Configure realistic floor, placed RACs, zones (including irregular polygon), and a partition wall
    c.put("/api/twin/floor", json={
        "shape": "rectangle",
        "width": 20.0,
        "length": 15.0,
        "thickness": 0.18,
        "elevation": 0.0,
        "unit": "ft",
        "floor_color": "#e2e8f0",
        "material": "matte",
        "opacity": 1.0,
    })
    c.put("/api/twin/layout", json={
        "racks": {
            "RAC001": {"x": -4.2, "z": -1.8, "rotation": 0, "placed": True},
            "RAC002": {"x": -2.4, "z": -1.8, "rotation": 0, "placed": True},
            "RAC003": {"x": 3.0, "z": -1.2, "rotation": 0, "placed": True},
            "RAC004": {"x": 4.8, "z": -1.2, "rotation": 0, "placed": True},
        }
    })
    c.post("/api/twin/zones", json={
        "name": "Server Zone",
        "points": [[-7.2, -5.4], [-0.6, -5.4], [-0.6, 3.0], [-7.2, 3.0]],
        "tile_w_ft": 2.0,
        "tile_l_ft": 2.0,
        "fill_color": "#2563eb",
        "grid_color": "#2563eb",
        "wall_color": "#475569",
        "wall_height": 0.85,
        "wall_thickness": 0.08,
        "grid_visible": True,
        "wall_visible": True,
        "rac_ids": ["RAC001", "RAC002"],
    })
    c.post("/api/twin/zones", json={
        "name": "Network & Power Zone",
        "points": [[0.6, -5.4], [7.8, -5.4], [7.8, 0.6], [4.2, 0.6], [4.2, 3.6], [0.6, 3.6]],
        "tile_w_ft": 2.0,
        "tile_l_ft": 2.0,
        "fill_color": "#0e9f6e",
        "grid_color": "#0e9f6e",
        "wall_color": "#475569",
        "wall_height": 0.85,
        "wall_thickness": 0.08,
        "grid_visible": True,
        "wall_visible": True,
        "rac_ids": ["RAC003", "RAC004"],
    })
    c.put("/api/twin/walls", json={
        "walls": [
            {"id": "CW001", "start": [-7.2, 4.5], "end": [0.6, 4.5], "height": 0.9, "thickness": 0.08, "color": "#475569"},
        ]
    })

    print(f"DEMO SERVER READY on http://127.0.0.1:5055 (temp dir: {tmp})", flush=True)
    app.run(host="127.0.0.1", port=5055, debug=False, threaded=True, use_reloader=False)


if __name__ == "__main__":
    main()
