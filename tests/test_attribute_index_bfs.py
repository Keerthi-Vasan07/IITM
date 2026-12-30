"""Comprehensive tests & benchmarks for Dynamic Attribute Indexing + Undirected BFS."""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import pytest

from backend import bfs_search, config
from backend.app import create_app
from backend.attribute_index import AttributeIndex
from backend.dataset import Dataset

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def isolated(tmp_path):
    data = tmp_path / "data"
    storage = tmp_path / "storage"
    shutil.copytree(ROOT / "data", data)
    storage.mkdir()
    return data, storage, tmp_path / "NO_WB.xlsx"


# ------------------------------------------------------------------ 1. Existing data indexing
def test_initial_indexing_of_existing_dataset():
    ds = Dataset(ROOT / "data")
    st = ds.attr_index.stats()
    assert st["total_nodes"] == len(ds.records)
    assert st["total_indexed_attributes"] > 0
    assert "email" in st["indexed_fields"]
    assert ("mobile_no" in st["indexed_fields"] or "alternate_contact" in st["indexed_fields"])
    assert "machine_number" in st["indexed_fields"]
    assert "rac_name" in st["indexed_fields"]
    assert "pdu_name" in st["indexed_fields"]

    # Search existing person by email and contact/mobile
    sample_p = next(ds.records[pid] for pid in ds.ids_by_type["PERSON"] if ds.records[pid].get("email"))
    tier_e, hits_e = ds.attr_index.lookup(sample_p["email"].upper())
    assert tier_e == "exact" and sample_p["id"] in hits_e

    contact_p = next((ds.records[pid] for pid in ds.ids_by_type["PERSON"] if ds.records[pid].get("mobile_no") or ds.records[pid].get("alternate_contact")), None)
    if contact_p:
        cval = contact_p.get("mobile_no") or contact_p.get("alternate_contact")
        tier_m, hits_m = ds.attr_index.lookup(f"  {cval}  ")
        assert tier_m in ("exact", "partial") and contact_p["id"] in hits_m

    # Search existing machine & RAC
    m0 = ds.records[ds.ids_by_type["MACHINE"][0]]
    tier_mac, hits_mac = ds.attr_index.lookup(m0["machine_number"])
    assert tier_mac == "exact" and m0["id"] in hits_mac

    r0 = ds.records[ds.ids_by_type["RAC"][0]]
    tier_rac, hits_rac = ds.attr_index.lookup(r0["rac_name"])
    assert tier_rac == "exact" and r0["id"] in hits_rac


# ------------------------------------------------------------------ 2. Duplicate names, incremental CRUD, null handling
def test_incremental_create_update_delete_and_duplicates():
    idx = AttributeIndex()
    idx.index_node("PERSON-001", {"id": "PERSON-001", "name": "Arun", "email": "Arun1@iitm.ac.in", "mobile_no": "9876543210", "notes": None}, "PERSON")
    idx.index_node("PERSON-008", {"id": "PERSON-008", "name": "Arun", "email": "arun2@iitm.ac.in", "mobile_no": ""}, "PERSON")

    # Multiple nodes with identical name are preserved (not overwritten)
    tier, hits = idx.lookup("arun")
    assert tier == "exact" and set(hits) == {"PERSON-001", "PERSON-008"}

    # Email normalized to lowercase
    tier, hits = idx.lookup("ARUN1@IITM.AC.IN")
    assert tier == "exact" and set(hits) == {"PERSON-001"}

    # Update email: old email MUST disappear, new email MUST match
    idx.update_node("PERSON-001", {"id": "PERSON-001", "name": "Arun", "email": "arun.new@iitm.ac.in", "mobile_no": "9876543210"}, "PERSON")
    assert idx.lookup_exact("arun1@iitm.ac.in") == {}
    assert set(idx.lookup_exact("arun.new@iitm.ac.in")) == {"PERSON-001"}

    # Delete node: completely gone from every index
    idx.remove_node("PERSON-001")
    assert idx.lookup_exact("arun.new@iitm.ac.in") == {}
    assert idx.lookup_exact("9876543210") == {}
    assert set(idx.lookup_exact("arun")) == {"PERSON-008"}


# ------------------------------------------------------------------ 3. Dynamic attributes & new entity types
def test_dynamic_custom_attributes_and_new_entity_type(isolated):
    data, storage, wb = isolated
    # Add a new custom entity type + custom attributes dynamically
    etypes_path = data / "entity_types.json"
    etypes = {"SENSOR": {"file": "sensor.json", "label": "Sensor", "plural": "Sensors", "display": "sensor_code", "identifiers": ["sensor_code"]}}
    etypes_path.write_text(json.dumps(etypes), encoding="utf-8")
    (data / "sensor.json").write_text(json.dumps([
        {
            "id": "SENSOR0001",
            "type": "SENSOR",
            "attributes": {
                "sensor_code": "TEMP-RACK-99",
                "custom_asset_code": "IITM-XYZ-100",
                "processor": "AMD EPYC",
                "gpu": "NVIDIA H100",
            },
        }
    ]), encoding="utf-8")

    try:
        app = create_app(data_dir=data, storage_dir=storage, workbook_path=wb, watch=False)
        c = app.test_client()

        # Search by newly added dynamic attributes via /api/search and /api/search/graph
        for q in ("IITM-XYZ-100", "NVIDIA H100", "TEMP-RACK-99", "epyc"):
            r = c.get("/api/search", query_string={"q": q}).get_json()
            assert r["total"] >= 1, f"Expected match for {q}"
            assert any(m["id"] == "SENSOR0001" for m in r["matches"])

        g = c.get("/api/search/graph", query_string={"q": "IITM-XYZ-100", "depth": 2}).get_json()
        assert g["selected_start"]["id"] == "SENSOR0001"
    finally:
        config.sync_custom_entities({})


# ------------------------------------------------------------------ 4. Undirected BFS, cycles, depth control & API persistence
def test_undirected_bfs_depth_cycles_and_restart_persistence(isolated):
    data, storage, wb = isolated
    app = create_app(data_dir=data, storage_dir=storage, workbook_path=wb, watch=False)
    c = app.test_client()

    # Create a new machine + person and verify immediate + post-restart searchability
    rac_id = c.get("/api/entities?type=RAC").get_json()[0]["id"]
    cr = c.post("/api/machines", json={
        "rac_id": rac_id,
        "machine": {"machine_number": "M-BFS-777", "hostname": "bfs777.iitm.ac.in", "gpu_model": "H100-NVL"},
        "person": {"name": "Dr. BFS Tester", "email": "bfs.tester@iitm.ac.in", "mobile_no": "9123456789", "department": "AI"},
        "power": {"pdu_1": "PDU1-ZG"},
    })
    assert cr.status_code == 201
    mid = cr.get_json()["id"]

    # Immediate search by email -> BFS depth 0, 1, 2
    g0 = c.get("/api/search/graph", query_string={"q": "bfs.tester@iitm.ac.in", "depth": 0}).get_json()
    assert g0["bfs"]["visited_count"] == 1

    g1 = c.get("/api/search/graph", query_string={"q": "bfs.tester@iitm.ac.in", "depth": 1}).get_json()
    ids_d1 = {n["id"] for n in g1["bfs"]["nodes"]}
    assert mid in ids_d1

    g2 = c.get("/api/search/graph", query_string={"q": "bfs.tester@iitm.ac.in", "depth": 2}).get_json()
    ids_d2 = {n["id"] for n in g2["bfs"]["nodes"]}
    assert rac_id in ids_d2  # Person -> Machine (depth 1) -> RAC (depth 2)

    # Restart app and verify index rebuilds from JSON/SQLite cleanly
    app2 = create_app(data_dir=data, storage_dir=storage, workbook_path=wb, watch=False)
    c2 = app2.test_client()
    g_restart = c2.get("/api/search/graph", query_string={"q": "H100-NVL", "depth": "unlimited"}).get_json()
    assert g_restart["selected_start"]["id"] == mid
    assert g_restart["bfs"]["visited_count"] > 2


# ------------------------------------------------------------------ 5. Benchmark (linear scan vs AttributeIndex + BFS)
def test_benchmark_index_vs_linear_scan():
    ds = Dataset(ROOT / "data")
    records = ds.records
    queries = ["M325", "RAC-01", "PDU1-ZG", ds.records[ds.ids_by_type["PERSON"][0]].get("email", "")]
    queries = [q for q in queries if q]

    t0 = time.perf_counter()
    idx = AttributeIndex(ds.records, ds.type_of)
    build_ms = (time.perf_counter() - t0) * 1000.0

    # Linear scan baseline
    iters = 500
    t1 = time.perf_counter()
    for _ in range(iters):
        for q in queries:
            nq = q.strip().casefold()
            _ = [eid for eid, rec in records.items() if any(str(v).strip().casefold() == nq for v in rec.values())]
    linear_us = ((time.perf_counter() - t1) * 1e6) / (iters * len(queries))

    # Indexed exact lookup
    t2 = time.perf_counter()
    for _ in range(iters):
        for q in queries:
            idx.lookup(q)
    indexed_us = ((time.perf_counter() - t2) * 1e6) / (iters * len(queries))

    # Full search + BFS
    t3 = time.perf_counter()
    for _ in range(200):
        bfs_search.search_with_bfs(ds, queries[0], max_depth=3)
    bfs_us = ((time.perf_counter() - t3) * 1e6) / 200.0

    st = idx.stats()
    print(f"\nBENCHMARK: nodes={st['total_nodes']} edges={len(ds.edges)} attrs={st['total_indexed_attributes']} "
          f"build={build_ms:.2f}ms linear={linear_us:.2f}us indexed={indexed_us:.2f}us full_bfs={bfs_us:.2f}us "
          f"mem={st['approx_memory_bytes']}B")
    assert st["total_nodes"] > 0
