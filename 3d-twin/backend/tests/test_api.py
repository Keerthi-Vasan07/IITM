import os; os.environ["DATABASE_URL"] = "sqlite:///./test.db"
import pytest
from fastapi.testclient import TestClient
import app as A
@pytest.fixture()
def c():
    A.Base.metadata.drop_all(A.engine)
    with TestClient(A.app) as c: yield c
def test_zones_and_dashboard(c):
    assert len(c.get("/api/zones").json()) == 5 and c.get("/api/dashboard/stats").json()["zones"] == 5
def test_rack_grid_bounds_overlap(c):
    z = c.get("/api/zones/A").json(); cx = (z["x"] + z["w"] / 2) * A.ROOM_W; cz = (z["y"] + z["h"] / 2) * A.ROOM_D
    c.post("/api/racks", json={"id": "R2", "name": "r2"})
    assert c.post("/api/racks/DEMO-RAC1/place", json={"x": cx, "z": cz, "zone_id": "A"}).status_code == 200
    assert c.post("/api/racks/R2/place", json={"x": cx, "z": cz, "zone_id": "A"}).status_code == 409
    assert c.post("/api/racks/R2/place", json={"x": 19.5, "z": 1, "zone_id": "A"}).status_code == 422
def test_u_space(c):
    c.post("/api/equipment", json={"name": "4U", "u_size": 4}); eid = c.get("/api/equipment").json()[-1]["id"]
    c.post("/api/machines", json={"id": "M2", "equipment_id": eid}); c.post("/api/machines", json={"id": "M3", "equipment_id": 1})
    assert c.post("/api/rack-placements", json={"rack_id": "DEMO-RAC1", "machine_id": "DEMO-M1", "u_position": 40}).status_code == 201  # 2U: 40-41
    assert c.post("/api/rack-placements", json={"rack_id": "DEMO-RAC1", "machine_id": "M2", "u_position": 41}).status_code == 422
    assert c.post("/api/rack-placements", json={"rack_id": "DEMO-RAC1", "machine_id": "M2", "u_position": 38}).status_code == 409
    assert c.post("/api/rack-placements", json={"rack_id": "DEMO-RAC1", "machine_id": "M2", "u_position": 39}).status_code == 409
    assert c.post("/api/rack-placements", json={"rack_id": "DEMO-RAC1", "machine_id": "M3", "u_position": 42}).status_code == 201
    assert c.post("/api/rack-placements", json={"rack_id": "DEMO-RAC1", "machine_id": "M2", "u_position": 38}).status_code == 409
    u = c.get("/api/racks/DEMO-RAC1/usage").json(); assert (u["used_u"], u["remaining_u"]) == (3, 39)
    assert c.post("/api/rack-placements", json={"rack_id": "DEMO-RAC1", "machine_id": "M2", "u_position": 1}).status_code == 201
    assert c.get("/api/racks/DEMO-RAC1/usage").json()["used_u"] == 7
    assert c.post("/api/rack-placements", json={"rack_id": "DEMO-RAC1", "machine_id": "M2", "u_position": 1}).status_code == 409
def test_power_chain_and_refs(c):
    ch = c.get("/api/machines/DEMO-M1/power-chain").json()
    assert ch["pdu"]["id"] == "DEMO-PDU1" and ch["ups"]["id"] == "DEMO-UPS1" and ch["db"]["id"] == "DEMO-DB1"
    assert c.post("/api/pdus", json={"id": "P9", "ups_id": "NOPE"}).status_code == 422
    assert c.delete("/api/ups/DEMO-UPS1").status_code == 409
def test_search(c):
    assert any(r["kind"] == "racks" for r in c.get("/api/search/global", params={"q": "DEMO-RAC"}).json())

def test_actual_iitm_racs_are_seeded_separately_from_demo(c):
    rows = c.get('/api/racks').json()
    actual = {r['id']: r for r in rows if not r.get('demo')}
    assert actual['RAC001']['name'] == 'RAC-01'
    assert actual['RAC002']['name'] == 'RAC-02'
    assert actual['RAC001']['total_u'] == 42
    assert actual['RAC002']['total_u'] == 42
    # No surveyed floor coordinates were supplied, so actual RACs start unplaced.
    assert actual['RAC001']['placed'] is False
    assert actual['RAC002']['placed'] is False
    assert c.get('/api/dashboard/stats').json()['racks'] == 2
