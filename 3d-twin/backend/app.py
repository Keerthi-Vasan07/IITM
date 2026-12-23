import os, json, sys, mimetypes
from pathlib import Path

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("application/javascript", ".mjs")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("application/json", ".json")
mimetypes.add_type("image/svg+xml", ".svg")
from fastapi import FastAPI, HTTPException, Depends
from sqlalchemy import create_engine, Column, Integer, String, Float, Boolean, ForeignKey, or_
from sqlalchemy.orm import declarative_base, sessionmaker, Session

DB_URL = os.getenv("DATABASE_URL", "sqlite:///./iitm.db")  # postgresql+psycopg2://user:pw@host/db
GRID = float(os.getenv("GRID_SIZE", "0.6"))
ROOM_W, ROOM_D = float(os.getenv("ROOM_W", "20")), float(os.getenv("ROOM_D", "15"))  # placeholder metres, configurable
engine = create_engine(DB_URL, connect_args={"check_same_thread": False} if DB_URL.startswith("sqlite") else {})
from sqlalchemy import event
if DB_URL.startswith("sqlite"):
    event.listen(engine, "connect", lambda c, _: c.execute("PRAGMA foreign_keys=ON"))
SessionLocal = sessionmaker(bind=engine)
Base = declarative_base()

def C(t=String, *a, **k): return Column(t, *a, **k)
class Zone(Base):
    __tablename__ = "zones"; id = C(String, primary_key=True); x = C(Float); y = C(Float); w = C(Float); h = C(Float)
class Person(Base):
    __tablename__ = "persons"; id = C(Integer, primary_key=True); name = C(String, nullable=False); email = C(String); demo = C(Boolean, default=False)
class DBoard(Base):
    __tablename__ = "dbs"; id = C(String, primary_key=True); name = C(String); demo = C(Boolean, default=False)
class MCB(Base):
    __tablename__ = "mcbs"; id = C(String, primary_key=True); rating_a = C(Float); db_id = C(String, ForeignKey("dbs.id")); demo = C(Boolean, default=False)
class UPS(Base):
    __tablename__ = "ups"; id = C(String, primary_key=True); capacity_kva = C(Float); mcb_id = C(String, ForeignKey("mcbs.id")); demo = C(Boolean, default=False)
class PDU(Base):
    __tablename__ = "pdus"; id = C(String, primary_key=True); sockets = C(Integer, default=8); ups_id = C(String, ForeignKey("ups.id")); demo = C(Boolean, default=False)
class Socket(Base):
    __tablename__ = "sockets"; id = C(Integer, primary_key=True); pdu_id = C(String, ForeignKey("pdus.id"), nullable=False); number = C(Integer, nullable=False)
class Rack(Base):
    __tablename__ = "racks"; id = C(String, primary_key=True); name = C(String); zone_id = C(String, ForeignKey("zones.id"))
    x = C(Float); z = C(Float); rotation = C(Integer, default=0); total_u = C(Integer, default=42)
    width = C(Float, default=0.6); depth = C(Float, default=1.0); height = C(Float, default=2.0); placed = C(Boolean, default=False); demo = C(Boolean, default=False)
class Equipment(Base):  # catalogue
    __tablename__ = "equipment"; id = C(Integer, primary_key=True); name = C(String); category = C(String); manufacturer = C(String)
    model = C(String); u_size = C(Integer, nullable=False); power_w = C(Float); description = C(String)
class Machine(Base):
    __tablename__ = "machines"; id = C(String, primary_key=True); name = C(String); person_id = C(Integer, ForeignKey("persons.id"))
    equipment_id = C(Integer, ForeignKey("equipment.id")); socket_id = C(Integer, ForeignKey("sockets.id")); specs = C(String); demo = C(Boolean, default=False)
class RackPlacement(Base):
    __tablename__ = "rack_placements"; id = C(Integer, primary_key=True); rack_id = C(String, ForeignKey("racks.id"), nullable=False)
    machine_id = C(String, ForeignKey("machines.id"), unique=True); u_position = C(Integer, nullable=False); u_size = C(Integer, nullable=False)
class FloorLayout(Base):
    __tablename__ = "floor_layouts"; id = C(Integer, primary_key=True); name = C(String); snapshot = C(String)

MODELS = {"persons": Person, "dbs": DBoard, "mcbs": MCB, "ups": UPS, "pdus": PDU, "sockets": Socket, "racks": Rack,
          "equipment": Equipment, "machines": Machine, "zones": Zone, "layouts": FloorLayout, "rack-placements": RackPlacement}
app = FastAPI(title="IITM 3D Infrastructure Digital Twin")

def db():
    s = SessionLocal()
    try: yield s
    finally: s.close()
def row(o): return {c.name: getattr(o, c.name) for c in o.__table__.columns}
def bad(msg, code=422): raise HTTPException(code, msg)

def footprint(r, x, z, rot):
    w, d = (r.width, r.depth) if rot % 180 == 0 else (r.depth, r.width)
    return x - w / 2, z - d / 2, x + w / 2, z + d / 2
def zone_box(zn): return zn.x * ROOM_W, zn.y * ROOM_D, (zn.x + zn.w) * ROOM_W, (zn.y + zn.h) * ROOM_D

def validate_rack(s, r, x, z, rot, zone_id):
    zn = s.get(Zone, zone_id) or bad("unknown zone")
    if rot % 90: bad("rotation must be a multiple of 90")
    x0, z0, x1, z1 = footprint(r, x, z, rot); bx0, bz0, bx1, bz1 = zone_box(zn)
    if x0 < bx0 - 1e-9 or z0 < bz0 - 1e-9 or x1 > bx1 + 1e-9 or z1 > bz1 + 1e-9: bad("rack crosses zone boundary")
    for o in s.query(Rack).filter(Rack.placed, Rack.id != r.id):
        a0, b0, a1, b1 = footprint(o, o.x, o.z, o.rotation)
        if x0 < a1 and x1 > a0 and z0 < b1 and z1 > b0: bad(f"overlaps rack {o.id}", 409)

@app.post("/api/racks/{rid}/place")
def place_rack(rid: str, b: dict, s: Session = Depends(db)):
    r = s.get(Rack, rid) or bad("not found", 404)
    x, z, rot = round(b["x"] / GRID) * GRID, round(b["z"] / GRID) * GRID, b.get("rotation", 0)  # grid snap
    validate_rack(s, r, x, z, rot, b["zone_id"])
    r.x, r.z, r.rotation, r.zone_id, r.placed = x, z, rot, b["zone_id"], True; s.commit(); return row(r)
@app.post("/api/racks/{rid}/unplace")
def unplace(rid: str, s: Session = Depends(db)):
    r = s.get(Rack, rid) or bad("not found", 404); r.placed = False; s.commit(); return row(r)

def occupied(s, rid, exclude=None):
    return [p for p in s.query(RackPlacement).filter_by(rack_id=rid) if p.id != exclude]
@app.post("/api/rack-placements", status_code=201)
def install(b: dict, s: Session = Depends(db)):
    r = s.get(Rack, b["rack_id"]) or bad("unknown rack"); m = s.get(Machine, b["machine_id"]) or bad("unknown machine")
    eq = s.get(Equipment, m.equipment_id) if m.equipment_id else None
    size = eq.u_size if eq else b.get("u_size") or bad("u_size required")
    return _put(s, r, m, b["u_position"], size, None)
@app.put("/api/rack-placements/{pid}")
def move(pid: int, b: dict, s: Session = Depends(db)):
    p = s.get(RackPlacement, pid) or bad("not found", 404)
    r = s.get(Rack, b.get("rack_id", p.rack_id)) or bad("unknown rack")
    return _put(s, r, s.get(Machine, p.machine_id), b["u_position"], p.u_size, p)
def _put(s, r, m, u, size, existing):
    if u < 1 or u + size - 1 > r.total_u: bad(f"U{u} + {size}U exceeds {r.total_u}U rack")
    for o in occupied(s, r.id, existing.id if existing else None):
        if u <= o.u_position + o.u_size - 1 and u + size - 1 >= o.u_position: bad(f"occupied by {o.machine_id}", 409)
    if existing: existing.rack_id, existing.u_position = r.id, u; p = existing
    else:
        if s.query(RackPlacement).filter_by(machine_id=m.id).count(): bad("machine already installed", 409)
        p = RackPlacement(rack_id=r.id, machine_id=m.id, u_position=u, u_size=size); s.add(p)
    s.commit(); return row(p)
@app.delete("/api/rack-placements/{pid}")
def uninstall(pid: int, s: Session = Depends(db)):
    p = s.get(RackPlacement, pid) or bad("not found", 404); s.delete(p); s.commit(); return {"deleted": pid}  # power links untouched
@app.get("/api/racks/{rid}/usage")
def usage(rid: str, s: Session = Depends(db)):
    r = s.get(Rack, rid) or bad("not found", 404); used = sum(p.u_size for p in occupied(s, rid))
    return {"rack_id": rid, "total_u": r.total_u, "used_u": used, "remaining_u": r.total_u - used,
            "placements": [row(p) for p in occupied(s, rid)]}

@app.get("/api/machines/{mid}/power-chain")
def chain(mid: str, s: Session = Depends(db)):
    m = s.get(Machine, mid) or bad("not found", 404); out = {"machine": mid, "socket": None, "pdu": None, "ups": None, "mcb": None, "db": None}
    so = s.get(Socket, m.socket_id) if m.socket_id else None
    pdu = s.get(PDU, so.pdu_id) if so else None; ups = s.get(UPS, pdu.ups_id) if pdu and pdu.ups_id else None
    mcb = s.get(MCB, ups.mcb_id) if ups and ups.mcb_id else None; d = s.get(DBoard, mcb.db_id) if mcb and mcb.db_id else None
    for k, o in zip(["socket", "pdu", "ups", "mcb", "db"], [so, pdu, ups, mcb, d]): out[k] = row(o) if o else None
    return out
@app.get("/api/search/global")
def gsearch(q: str, s: Session = Depends(db)):
    res = []
    for kind in ["racks", "machines", "persons", "pdus", "ups", "mcbs", "dbs"]:
        res += [{"kind": kind, **o} for o in list_(kind, q, s)]
    return res
@app.get("/api/dashboard/stats")
def stats(s: Session = Depends(db)):
    tot = sum(r.total_u for r in s.query(Rack) if not r.demo)
    placed_racks = [r for r in s.query(Rack).filter_by(placed=True) if not r.demo]
    return {"zones": s.query(Zone).count(), "racks": s.query(Rack).filter_by(demo=False).count(),
            "machines": 0, "installed_u": 0, "available_u": tot,
            "pdus": 0, "ups": 0, "mcbs": 0, "dbs": 0,
            "racks_per_zone": {z.id: sum(1 for r in placed_racks if r.zone_id == z.id) for z in s.query(Zone)}}

ZONES = {"A": (0, 0, .48, .33), "B": (.48, 0, .52, .33), "C": (0, .33, .48, .29), "D": (.48, .33, .52, .29), "E": (0, .62, 1, .38)}
def seed(s):
    # Keep the original editable floor zones, but seed only RAC identities from
    # the canonical infrastructure dataset. Physical floor coordinates remain
    # unplaced until a user configures the conceptual floor layout.
    if not s.query(Zone).count():
        s.add_all([Zone(id=k, x=v[0], y=v[1], w=v[2], h=v[3]) for k, v in ZONES.items()])
        s.flush()
    root = Path(__file__).resolve().parents[2]
    data_dir = Path(os.environ.get("IITM_DATA_DIR", root / "IITM-Infrastructure-Intelligence" / "data"))
    rac_file = data_dir / "rac.json"
    if rac_file.exists():
        for rac in json.loads(rac_file.read_text(encoding="utf-8")):
            if not s.get(Rack, rac["id"]):
                s.add(Rack(id=rac["id"], name=rac.get("rac_name", rac["id"]), total_u=int(rac.get("total_u") or 42), placed=False))
    # Preserve the original 3D project's isolated demo workspace for its existing
    # layout-editor API/tests. The unified UI filters every demo row out; these
    # records are never joined to or displayed as actual IITM inventory.
    if not s.get(Rack, "DEMO-RAC1"):
        s.add(DBoard(id="DEMO-DB1", name="Demo DB", demo=True)); s.flush()
        s.add(MCB(id="DEMO-MCB1", rating_a=63, db_id="DEMO-DB1", demo=True)); s.flush()
        s.add(UPS(id="DEMO-UPS1", capacity_kva=20, mcb_id="DEMO-MCB1", demo=True)); s.flush()
        s.add(PDU(id="DEMO-PDU1", ups_id="DEMO-UPS1", demo=True)); s.flush()
        s.add(Person(id=1, name="Demo Person", demo=True)); s.flush()
        s.add(Rack(id="DEMO-RAC1", name="Demo rack 1", demo=True)); s.flush()
        s.add(Socket(id=1, pdu_id="DEMO-PDU1", number=1))
        if not s.query(Equipment).count():
            s.add_all([Equipment(name=n, category=c, manufacturer="Generic", model=n, u_size=u, power_w=w, description="demo catalogue item") for n, c, u, w in
                       [("24-port switch", "NETWORK", 1, 60), ("Router", "NETWORK", 1, 80), ("Firewall", "NETWORK", 1, 120), ("Patch panel", "NETWORK", 1, 0),
                        ("Rack server", "COMPUTE", 2, 450), ("Blade chassis", "COMPUTE", 10, 3000), ("GPU server", "COMPUTE", 4, 2200),
                        ("NAS", "STORAGE", 2, 200), ("SAN", "STORAGE", 4, 600), ("Rack UPS", "POWER", 3, 0), ("Rack PDU", "POWER", 1, 0)]])
        s.flush()
        s.add(Machine(id="DEMO-M1", name="Demo server", person_id=1, equipment_id=5, socket_id=1, demo=True))
    s.commit()
@app.on_event("startup")
def startup():
    Base.metadata.create_all(engine)
    with SessionLocal() as s: seed(s)

# generic CRUD registered last so fixed routes take precedence
@app.get("/api/{kind}")
def list_(kind: str, q: str = "", s: Session = Depends(db)):
    M = MODELS.get(kind) or bad("unknown collection", 404)
    qs = s.query(M)
    if q:
        qs = qs.filter(or_(*[c.ilike(f"%{q}%") for c in M.__table__.columns if isinstance(c.type, String)]))
    return [row(o) for o in qs.all()]
@app.get("/api/{kind}/{id}")
def get_(kind: str, id: str, s: Session = Depends(db)):
    M = MODELS.get(kind) or bad("unknown collection", 404)
    o = s.get(M, int(id) if isinstance(M.id.type, Integer) else id) or bad("not found", 404); return row(o)
@app.post("/api/{kind}", status_code=201)
def create(kind: str, body: dict, s: Session = Depends(db)):
    M = MODELS.get(kind) or bad("unknown collection", 404)
    if kind == "racks" and body.get("placed"): bad("create unplaced, then POST /api/racks/{id}/place")
    for fk, T in [("pdu_id", PDU), ("ups_id", UPS), ("mcb_id", MCB), ("db_id", DBoard), ("socket_id", Socket), ("person_id", Person), ("zone_id", Zone)]:
        if body.get(fk) is not None and not s.get(T, body[fk]): bad(f"invalid reference {fk}")
    o = M(**{k: v for k, v in body.items() if k in M.__table__.columns.keys()}); s.add(o)
    try: s.commit()
    except Exception as e: s.rollback(); bad(str(e.__class__.__name__), 409)
    return row(o)
@app.put("/api/{kind}/{id}")
def update(kind: str, id: str, body: dict, s: Session = Depends(db)):
    M = MODELS.get(kind) or bad("unknown collection", 404)
    o = s.get(M, int(id) if isinstance(M.id.type, Integer) else id) or bad("not found", 404)
    if kind == "racks" and o.placed and ("total_u" in body):
        used = sum(p.u_size for p in s.query(RackPlacement).filter_by(rack_id=o.id))
        if body["total_u"] < used: bad("total_u below installed U")
    for k, v in body.items():
        if k in M.__table__.columns.keys() and k != "id": setattr(o, k, v)
    s.commit(); return row(o)
@app.delete("/api/{kind}/{id}")
def delete(kind: str, id: str, s: Session = Depends(db)):
    M = MODELS.get(kind) or bad("unknown collection", 404)
    o = s.get(M, int(id) if isinstance(M.id.type, Integer) else id) or bad("not found", 404)
    if kind == "racks" and s.query(RackPlacement).filter_by(rack_id=o.id).count(): bad("remove equipment first", 409)
    s.delete(o)
    try: s.commit()
    except Exception: s.rollback(); bad("record is referenced by others", 409)
    return {"deleted": id}



# Unified application gateway: Flask keeps ownership of the infrastructure graph
# and its existing management UI; FastAPI keeps ownership of the 3D floor layout.
ROOT_DIR = Path(__file__).resolve().parents[2]
INFRA_ROOT = ROOT_DIR / "IITM-Infrastructure-Intelligence"
if str(INFRA_ROOT) not in sys.path:
    sys.path.insert(0, str(INFRA_ROOT))
try:
    from backend.app import create_app as create_infrastructure_app
    from starlette.middleware.wsgi import WSGIMiddleware
    infrastructure_app = create_infrastructure_app(
        data_dir=os.environ.get("IITM_DATA_DIR") or INFRA_ROOT / "data",
        storage_dir=os.environ.get("IITM_STORAGE_DIR") or INFRA_ROOT / "storage",
        static_dir=INFRA_ROOT / "frontend" / "dist",
    )
    app.mount("/management", WSGIMiddleware(infrastructure_app))
except Exception as exc:
    # Keep the 3D API diagnosable even if the management service cannot load.
    app.state.management_mount_error = f"{exc.__class__.__name__}: {exc}"

# Production static hosting. In development Vite serves the 3D frontend and
# proxies /api and /management to this FastAPI process.
DIST_DIR = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if DIST_DIR.is_dir():
    from fastapi.staticfiles import StaticFiles
    app.mount("/", StaticFiles(directory=str(DIST_DIR), html=True), name="twin-frontend")
