"""Documented shorthand forms behave exactly like their long forms."""
from conftest import S, by, col, run, strip_meta, step


def test_string_shorthands_equal_long_forms(mini):
    long = {"from": {"entity": "PERSON"}, "expand": [step("ASSOCIATED_WITH", "MACHINE", alias="machine")],
            "group_by": [{"alias": "subject", "field": "department"}],
            "measures": [{"name": "n", "fn": "count", "alias": "machine"}],
            "order_by": [{"by": "n", "dir": "desc"}]}
    short = {"from": {"entity": "PERSON"}, "expand": [step("ASSOCIATED_WITH", "MACHINE", alias="machine")],
             "group_by": ["subject.department"], "measures": [{"name": "n", "fn": "count", "alias": "machine"}],
             "order_by": ["-n"]}
    a, b = run(mini, long), run(mini, short)
    assert strip_meta(a)["rows"] == strip_meta(b)["rows"] and by(a, "subject.department", "n") == {"CS": 5, "EE": 2, "ME": 0}


def test_select_string_shorthand(mini):
    r = run(mini, {"from": {"entity": "MACHINE", "refs": ["M103"]}, "select": ["subject", "subject.memory_in_gb"]})
    assert r["rows"][0]["subject.memory_in_gb"] == 512 and r["rows"][0][S] == "M103"


def test_direction_aliases_out_and_in(mini):
    a = run(mini, {"from": {"entity": "RAC", "refs": ["RAC-A"]},
                   "expand": [{"relation": "INSTALLED_IN", "direction": "in", "to": "MACHINE", "alias": "m"}],
                   "select": ["m"]})
    b = run(mini, {"from": {"entity": "RAC", "refs": ["RAC-A"]},
                   "expand": [{"relation": "INSTALLED_IN", "direction": "reverse", "to": "MACHINE", "alias": "m"}],
                   "select": ["m"]})
    assert col(a, "m") == col(b, "m") == ["M101", "M102", "M104", "M107"]


def test_relation_and_to_may_be_omitted_when_unambiguous(mini):
    r = run(mini, {"from": {"entity": "PERSON", "refs": ["Alice Rao"]}, "expand": [{"to": "MACHINE", "alias": "m"}],
                   "select": ["m"]})
    assert col(r, "m") == ["M101", "M102", "M103"]


def test_default_alias_naming_and_duplicates(mini):
    r = run(mini, {"from": {"entity": "MACHINE", "refs": ["M101"]},
                   "expand": [{"relation": "CONNECTED_TO_PDU", "to": "PDU"},
                              {"relation": "CONNECTED_TO_PDU", "to": "PDU", "from": "subject"}]})
    assert [c["key"] for c in r["columns"]] == ["subject", "pdu", "pdu_2"]


def test_include_supporting_false_drops_lists_but_keeps_accounting(mini):
    r = run(mini, {"from": {"entity": "RAC", "refs": ["RAC-A"]},
                   "expand": [step("INSTALLED_IN", "MACHINE", "reverse", alias="machine")],
                   "measures": [{"name": "w", "fn": "sum", "alias": "machine", "field": "power_watts"}]},
            include_supporting=False)
    c = r["rows"][0]["_calc"]["w"]
    assert c["supporting"] == [] and (c["n_included"], c["n_excluded"], c["status"]) == (3, 1, "partial")
