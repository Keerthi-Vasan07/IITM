"""Data quality, REST API, caching, determinism."""
import json
import threading

import pytest

from backend.app import create_app
from backend.presets import presets
from backend.quality import run_quality
from conftest import FIXTURE, REAL, run, strip_meta


# ----------------------------------------------------------------- quality
def cats(q, cat):
    return [i for i in q["issues"] if i["category"] == cat]


def test_quality_fixture_detects_every_seeded_problem(mini):
    q = run_quality(mini)
    assert len(cats(q, "missing_reference")) == 1                       # dangling edge PERSON9999
    assert len(cats(q, "duplicate_edge")) == 1
    assert any(i["entity_display"] == "S1" for i in cats(q, "duplicate_assignment"))      # socket shared by 2 PDUs
    assert any(i["entity_display"] == "M107" for i in cats(q, "duplicate_assignment"))    # machine with 2 owners
    assert any("10.0.0.1" in i["message"] for i in cats(q, "duplicate_value"))
    assert any(i["entity_display"] == "M105" and "power_watts" in i["message"] for i in cats(q, "inconsistent_resource"))
    assert any(i["entity_display"] == "RAC-B" and "used_u=6" in i["message"] for i in cats(q, "inconsistent_resource"))
    assert any(i["entity_display"] == "M105" and "n/a" in i["message"] for i in cats(q, "invalid_value"))
    m108 = [i["message"] for i in cats(q, "missing_relationship") if i["entity_display"] == "M108"]
    assert any("RAC" in m for m in m108) and any("PDU" in m for m in m108) and any("person" in m for m in m108)
    assert any("Bob Iyer" in i["message"] for i in cats(q, "possible_duplicate_person"))
    assert any(i["entity_display"] == "S3" for i in cats(q, "missing_relationship"))
    assert q["by_severity"]["error"] >= 1


def test_quality_real_data_findings(real):
    q = run_quality(real)
    assert any(i["entity_display"] == "Soc3-ZG" for i in cats(q, "duplicate_assignment"))
    assert {i["entity_display"] for i in cats(q, "invalid_value") if "ip_address" in i["message"]} == {"M327", "M320"}
    assert len(cats(q, "possible_duplicate_person")) == 2
    assert any("MCB2DB1-ZG" == i["entity_display"] for i in cats(q, "inconsistent_connection"))
    assert len(cats(q, "unmodelled_device")) == 4
    assert any("M1035" == i["entity_display"] and "u_size" in i["message"] for i in cats(q, "missing_field"))
    assert any("UPS capacity" in i["message"] for i in cats(q, "unrecorded_attribute"))
    assert q["by_severity"].get("error", 0) == 0                        # supplied data has no hard errors


def test_quality_never_exposes_contact_values(real):
    blob = json.dumps(run_quality(real))
    assert "@iitm.ac.in" not in blob and "9463726318" not in blob


def test_quality_does_not_modify_data(real, raw):
    run_quality(real)
    assert all(real.records[m["id"]] == m for m in raw["machine"])


# --------------------------------------------------------------------- API
@pytest.fixture()
def client(tmp_path):
    app = create_app(data_dir=REAL, storage_dir=tmp_path)
    return app.test_client()


def post(c, spec, **kw):
    return c.post("/api/query/execute", json=dict(spec=spec, **kw))


def test_api_health_and_schema(client):
    h = client.get("/api/health").json
    assert h["counts"]["MACHINE"] == 24 and h["contacts_visible"] is False
    sch = client.get("/api/schema").json
    assert "MACHINE" in sch["entities"] and any(r["relation"] == "CONNECTED_TO_UPS" for r in sch["relationships"])
    assert client.get("/api/schema/values?entity=RAC&field=rac_name").json["total_distinct"] == 2
    assert client.get("/api/schema/values?entity=PERSON&field=email").status_code == 403
    assert client.get("/api/schema/values?entity=PERSON&field=nope").status_code == 404


def test_api_execute_and_validation_errors(client):
    ok = post(client, {"from": {"entity": "MACHINE", "refs": ["M325"]}, "select": [{"alias": "subject", "field": "power_watts"}]})
    assert ok.status_code == 200 and ok.json["rows"][0]["subject.power_watts"] == 750
    bad = post(client, {"from": {"entity": "MACHINE"}, "where": {"field": "zzz", "op": "eq", "value": 1}})
    assert bad.status_code == 400 and bad.json["issues"][0]["code"] == "FIELD_NOT_FOUND"
    assert client.post("/api/query/execute", data="not json", content_type="application/json").status_code == 400
    assert client.post("/api/query/execute", json={"nospec": 1}).status_code == 400


def test_api_ambiguity_is_200_with_candidates(client):
    r = post(client, {"from": {"entity": "PERSON", "refs": ["Prof.Manivannan"]}})
    assert r.status_code == 200 and r.json["status"] == "ambiguous" and len(r.json["ambiguities"][0]["matches"]) == 2


def test_api_pagination(client):
    spec = {"from": {"entity": "MACHINE"}, "select": [{"alias": "subject"}], "order_by": [{"by": "subject"}]}
    p = post(client, spec, page={"offset": 20, "size": 10}).json
    assert p["page"] == {"offset": 20, "size": 10, "total_rows": 24, "returned": 4}


def test_api_privacy_and_token(client, monkeypatch):
    spec = {"from": {"entity": "PERSON", "refs": ["Prof. Hamsa priya"]}, "select": [{"alias": "subject", "field": "email"}]}
    assert post(client, spec).json["rows"][0]["subject.email"] == "[restricted]"
    monkeypatch.setenv("IITM_ACCESS_TOKEN", "s3cret")
    assert post(client, spec, ).json["rows"][0]["subject.email"] == "[restricted]"
    good = client.post("/api/query/execute", json={"spec": spec}, headers={"X-Access-Token": "s3cret"})
    assert good.json["rows"][0]["subject.email"] == "hamsa@iitm.ac.in"
    wrong = client.post("/api/query/execute", json={"spec": spec}, headers={"X-Access-Token": "nope"})
    assert wrong.json["rows"][0]["subject.email"] == "[restricted]"
    assert client.get("/api/entity/PERSON0006").json["record"]["email"] == "[restricted]"
    assert client.get("/api/entity/PERSON0006", headers={"X-Access-Token": "s3cret"}).json["record"]["email"] == "hamsa@iitm.ac.in"
    assert client.post("/api/admin/reload").status_code == 403


def test_api_saved_queries_lifecycle(client):
    spec = {"title": "t", "from": {"entity": "RAC"}, "select": [{"alias": "subject"}]}
    c = client.post("/api/saved", json={"name": "My RACs", "spec": spec})
    assert c.status_code == 201
    qid = c.json["id"]
    assert [q["name"] for q in client.get("/api/saved").json] == ["My RACs"]
    u = client.put(f"/api/saved/{qid}", json={"name": "Renamed", "spec": dict(spec, limit=1)})
    assert u.json["name"] == "Renamed" and u.json["spec"]["limit"] == 1
    assert post(client, u.json["spec"], saved_id=qid).status_code == 200
    assert client.get("/api/saved").json[0]["run_count"] == 1
    assert client.post("/api/saved", json={"name": "bad", "spec": {"from": {"entity": "NOPE"}}}).status_code == 400
    assert client.post("/api/saved", json={"name": "", "spec": spec}).status_code == 400
    assert client.delete(f"/api/saved/{qid}").status_code == 200
    assert client.delete(f"/api/saved/{qid}").status_code == 404


def test_api_history_records_and_clears(client):
    spec = {"from": {"entity": "RAC"}, "select": [{"alias": "subject"}]}
    post(client, spec); post(client, spec, record=False)
    h = client.get("/api/history").json
    assert len(h) == 1 and h[0]["spec"]["from"]["entity"] == "RAC" and h[0]["rows"] == 2
    client.delete("/api/history")
    assert client.get("/api/history").json == []


def test_api_explorer_endpoints(client):
    d = client.get("/api/entity/MACHINE0001").json
    assert d["record"]["machine_number"] == "M325" and any(r["relation"] == "INSTALLED_IN" for r in d["relations"])
    t = client.get("/api/entity/PDU0001/tree?direction=reverse&depth=1").json
    assert len(t["children"]) > 0
    p = client.get("/api/entity/MACHINE0001/paths").json
    assert p["complete_chain"] and p["paths"][0][-1]["type"] == "DB"
    down = client.get("/api/entity/DB0001/paths?direction=downstream").json
    assert any(x[-1]["type"] == "MACHINE" for x in down["paths"])
    assert client.get("/api/entity/NOPE").status_code == 404
    assert client.get("/api/search?q=M32").json["status"] == "ambiguous"


def test_api_overview_analytics_quality_presets(client):
    o = client.get("/api/overview").json
    cards = {c["key"]: c for c in o["cards"]}
    assert cards["machine_count"]["value"] == 24 and cards["recorded_power_w"]["value"] == 25700
    assert cards["rack_capacity_u"]["value"] == 84 and cards["pdu_total_sockets"]["status"] == "unsupported"
    assert len(client.get("/api/analytics").json) >= 8
    assert client.get("/api/quality").json["total"] > 0
    assert len(client.get("/api/presets").json) >= 15


def test_api_unknown_endpoint_and_spa(client):
    assert client.get("/api/nothing").status_code == 404
    assert client.get("/").status_code == 200


# --------------------------------------------------------- caching / determinism
def test_graph_loaded_once_across_many_queries(tmp_path):
    app = create_app(data_dir=REAL, storage_dir=tmp_path)
    c = app.test_client()
    for i in range(25):
        post(c, {"from": {"entity": "MACHINE"}, "where": {"field": "memory_in_gb", "op": "gt", "value": i}, "limit": 3}, record=False)
    assert app.extensions["store"].loads == 1


def test_result_cache_hit_and_identical_output(tmp_path):
    c = create_app(data_dir=REAL, storage_dir=tmp_path).test_client()
    spec = {"from": {"entity": "RAC"}, "select": [{"alias": "subject"}]}
    a, b = post(c, spec, record=False).json, post(c, spec, record=False).json
    assert a["meta"]["cache_hit"] is False and b["meta"]["cache_hit"] is True
    assert strip_meta(a) == strip_meta(b)


def test_dataset_reloads_when_files_change(tmp_path):
    import shutil
    d = tmp_path / "data"; shutil.copytree(FIXTURE, d)
    app = create_app(data_dir=d, storage_dir=tmp_path / "s")
    app.extensions["store"]._interval = 0
    c = app.test_client()
    n = lambda: c.get("/api/health").json["counts"]["MACHINE"]   # noqa: E731
    assert n() == 8
    m = json.loads((d / "machine.json").read_text()); m.pop()
    (d / "machine.json").write_text(json.dumps(m))
    assert n() == 7 and app.extensions["store"].loads == 2


def test_every_preset_is_deterministic(real, mini):
    from backend.dataset import Dataset
    fresh = Dataset(REAL)
    for p in presets():
        a, b = strip_meta(run(real, p["spec"])), strip_meta(run(fresh, p["spec"]))
        assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True), p["id"]


def test_thread_safety_of_concurrent_queries(real):
    spec = presets()[0]["spec"]
    expected = json.dumps(strip_meta(run(real, spec)), sort_keys=True)
    out = []
    ts = [threading.Thread(target=lambda: out.append(json.dumps(strip_meta(run(real, spec)), sort_keys=True))) for _ in range(8)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert out == [expected] * 8
