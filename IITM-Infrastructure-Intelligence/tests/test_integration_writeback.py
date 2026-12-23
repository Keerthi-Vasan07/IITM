import json
import shutil
from pathlib import Path

import pytest

from backend.dataset import Dataset
from backend.integration import update_from_workbook


def test_machine_person_and_pdu_edits_round_trip_through_workbook(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    data_dir = tmp_path / "data"
    shutil.copytree(root / "data", data_dir)
    workbook = tmp_path / "dataset_v1.xlsx"
    shutil.copy2(root / "dataset_v1.xlsx", workbook)
    monkeypatch.setenv("IITM_WORKBOOK_PATH", str(workbook))

    original = Dataset(data_dir)
    person_id = next(e["source"] for e in original.edges
                     if e.get("target") == "MACHINE0001" and e.get("relation") == "ASSOCIATED_WITH")
    update_from_workbook(
        data_dir, original, "MACHINE0001",
        {"hostname": "writeback-smoke-test", "connected_pdu_ids": ["PDU0001", "PDU0002"]},
        {"department": "WRITEBACK_TEST"}, person_id,
    )

    refreshed = Dataset(data_dir)
    assert refreshed.records["MACHINE0001"]["hostname"] == "writeback-smoke-test"
    assert refreshed.records[person_id]["department"] == "WRITEBACK_TEST"
    assert {e["target"] for e in refreshed.edges
            if e.get("source") == "MACHINE0001" and e.get("relation") == "CONNECTED_TO_PDU"} == {"PDU0001", "PDU0002"}
    assert len(refreshed.ids_by_type["MACHINE"]) == 24


def test_person_edit_that_would_merge_records_is_rejected(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    data_dir = tmp_path / "data"
    shutil.copytree(root / "data", data_dir)
    workbook = tmp_path / "dataset_v1.xlsx"
    shutil.copy2(root / "dataset_v1.xlsx", workbook)
    monkeypatch.setenv("IITM_WORKBOOK_PATH", str(workbook))
    dataset = Dataset(data_dir)

    with pytest.raises(ValueError, match="never merged automatically"):
        update_from_workbook(data_dir, dataset, "MACHINE0015", {},
                             {"name": "Prof.Sarith", "email": "sarith@iitm.ac.in"}, "PERSON0009")
