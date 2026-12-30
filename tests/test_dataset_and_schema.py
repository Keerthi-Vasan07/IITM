"""Dataset loading, indexes, schema discovery, computed fields (REAL data + fixture)."""
import json

from backend.schema import build_schema, field_info, field_values, type_paths
from conftest import REAL


def test_real_counts_match_source_files(real, raw):
    for etype, fname in [("PERSON", "person"), ("MACHINE", "machine"), ("RAC", "rac"), ("PDU", "pdu"),
                         ("SOCKET", "socket"), ("UPS", "ups"), ("MCB", "mcb"), ("DB", "db"), ("POWER", "power")]:
        assert len(real.ids_by_type[etype]) == len(raw[fname]), etype


def test_source_records_are_not_modified(real, raw):
    for m in raw["machine"]:
        assert real.records[m["id"]] == m
    # and the data on disk is byte-identical to the shipped original
    assert json.loads((REAL / "machine.json").read_text()) == raw["machine"]


def test_real_edges_all_valid_no_duplicates(real):
    assert real.bad_edges == [] and real.dup_edges == [] and real.shadowed == []
    assert sum(real.relations.values()) == 142


def test_relationship_catalogue_discovered(real):
    assert set(real.relations) == {
        ("PERSON", "ASSOCIATED_WITH", "MACHINE"), ("MACHINE", "INSTALLED_IN", "RAC"),
        ("PDU", "INSTALLED_IN", "RAC"), ("MACHINE", "POWERED_BY", "POWER"),
        ("MACHINE", "CONNECTED_TO_PDU", "PDU"), ("PDU", "CONNECTED_TO_SOCKET", "SOCKET"),
        ("SOCKET", "CONNECTED_TO_UPS", "UPS"), ("UPS", "CONNECTED_TO_MCB", "MCB"),
        ("MCB", "CONNECTED_TO_DB", "DB")}


def test_fixture_bad_and_duplicate_edges(mini):
    assert len(mini.bad_edges) == 1 and "PERSON9999" in mini.bad_edges[0]["reason"]
    assert len(mini.dup_edges) == 1
    # duplicate edge is not double counted in adjacency
    assert mini.walk("PERSON0001", [("ASSOCIATED_WITH", "forward", "MACHINE")]).count("MACHINE0001") == 1


def test_schema_fields_are_discovered_from_data(real):
    sch = build_schema(real)
    names = {f["name"] for f in sch["entities"]["MACHINE"]["fields"]}
    assert {"machine_number", "memory_in_gb", "power_watts", "missing_fields"} <= names
    assert field_info(real, "MACHINE", "memory_in_gb")["type"] == "number"
    assert field_info(real, "MACHINE", "memory_in_gb")["unit"] == "GB"
    assert field_info(real, "MACHINE", "hostname")["type"] == "string"
    assert field_info(real, "MACHINE", "positions")["type"] == "list"
    assert field_info(real, "PERSON", "email")["sensitive"] is False        # no field is restricted


def test_unrecorded_attributes_flagged(real):
    f = field_info(real, "PDU", "total_sockets")
    assert f["recorded"] is False and f["filled"] == 0
    assert any(u["entity"] == "MCB" and u["field"] == "rating" for u in build_schema(real)["unrecorded"])
    assert "rating" not in {x["name"] for x in build_schema(real)["entities"]["MCB"]["fields"]}


def test_field_values_for_dropdowns(real):
    v = field_values(real, "RAC", "rac_name")
    assert {x["value"] for x in v["values"]} == {"RAC-01", "RAC-02"} and v["total_distinct"] == 2


def test_type_paths(real):
    p = type_paths(real, "MACHINE", "DB")
    assert len(p) == 1 and [s["to"] for s in p[0]] == ["PDU", "SOCKET", "UPS", "MCB", "DB"]
    assert [s["to"] for s in type_paths(real, "PERSON", "RAC")[0]] == ["MACHINE", "RAC"]


def test_rack_computed_fields_real(real):
    rac1, rac2 = "RAC001", "RAC002"
    assert real.value(rac1, "computed_used_u") == 35 and real.value(rac1, "computed_remaining_u") == 7
    assert real.value(rac1, "utilization_pct") == 83.33
    assert real.value(rac2, "computed_used_u") == 28 and real.value(rac2, "machines_missing_u_size") == 1
    assert real.value(rac2, "positions_used_u") == 32          # M1035 has positions but no U size


def test_machine_u_size_vs_rack_total_are_distinct_fields(real):
    assert real.value("MACHINE0001", "u_size") == 2 and real.value("RAC001", "total_u") == 42


def test_neighbors_sorted_deterministically(real):
    ids = real.walk("PERSON0001", [("ASSOCIATED_WITH", "forward", "MACHINE")])
    assert ids == ["MACHINE0001", "MACHINE0002", "MACHINE0003", "MACHINE0004"]
