"""Spec validation, operator whitelist, privacy, resolution / ambiguity."""
import pytest

from backend.access import AUTHORISED, RESTRICTED
from backend.engine import validate
from backend.resolve import resolve
from backend.spec import SpecError
from conftest import S, col, run, step


def codes(ds, spec, access=RESTRICTED):
    r = validate(ds, spec, access)
    return [] if r["valid"] else [i["code"] for i in r["issues"]]


BASE = {"from": {"entity": "MACHINE"}}


def test_valid_spec_is_normalised(mini):
    r = validate(mini, {"from": {"entity": "PERSON"}, "expand": [step("ASSOCIATED_WITH", "MACHINE")],
                        "measures": [{"fn": "count", "alias": "machine"}]}, RESTRICTED)
    assert r["valid"] and r["spec"]["expand"][0]["alias"] == "machine" and r["spec"]["measures"][0]["name"] == "count_machine"
    assert r["spec"]["expand"][0]["relation"] == "ASSOCIATED_WITH"


@pytest.mark.parametrize("spec,code", [
    ("not-an-object", "INVALID_SPEC"),
    ({}, "MISSING_FROM"),
    ({"from": {"entity": "BANANA"}}, "UNKNOWN_ENTITY"),
    ({**BASE, "bogus": 1}, "UNKNOWN_KEY"),
    ({**BASE, "version": 2}, "UNSUPPORTED_VERSION"),
    ({"from": {"entity": "MACHINE", "ids": ["PERSON0001"]}}, "ENTITY_TYPE_MISMATCH"),
    ({"from": {"entity": "MACHINE", "ids": ["NOPE"]}}, "ENTITY_NOT_FOUND"),
    ({**BASE, "where": {"field": "zzz", "op": "eq", "value": 1}}, "FIELD_NOT_FOUND"),
    ({**BASE, "where": {"field": "hostname", "op": "regex", "value": ".*"}}, "OPERATOR_NOT_ALLOWED"),
    ({**BASE, "where": {"field": "memory_in_gb", "op": "contains", "value": "1"}}, "OPERATOR_NOT_ALLOWED"),
    ({**BASE, "where": {"field": "memory_in_gb", "op": "gt", "value": "abc"}}, "VALUE_NOT_NUMERIC"),
    ({**BASE, "where": {"field": "memory_in_gb", "op": "between", "value": [5, 1]}}, "INVALID_VALUE"),
    ({**BASE, "where": {"field": "memory_in_gb", "op": "in", "value": []}}, "INVALID_VALUE"),
    ({**BASE, "where": {"field": "hostname", "op": "eq"}}, "MISSING_VALUE"),
    ({**BASE, "where": {"field": "hostname", "op": "is_null", "value": 3}}, "UNEXPECTED_VALUE"),
    ({**BASE, "where": {"op": "and", "conditions": []}}, "EMPTY_GROUP"),
    ({**BASE, "where": {"op": "not", "conditions": [{"field": "os", "op": "eq", "value": "x"}] * 2}}, "INVALID_NOT"),
    ({**BASE, "where": {"field": "os", "op": "eq", "value": "x", "evil": "1"}}, "UNKNOWN_KEY"),
    ({**BASE, "where": {"nonsense": True}}, "INVALID_CONDITION"),
    ({**BASE, "expand": [step("INSTALLED_IN", "PERSON")]}, "INVALID_RELATIONSHIP_PATH"),
    ({"from": {"entity": "RAC"}, "expand": [{"direction": "reverse"}]}, "AMBIGUOUS_RELATIONSHIP"),
    ({**BASE, "expand": [{"relation": "INSTALLED_IN", "direction": "sideways"}]}, "INVALID_DIRECTION"),
    ({**BASE, "expand": [step("INSTALLED_IN", "RAC", alias="Bad Alias")]}, "INVALID_ALIAS"),
    ({**BASE, "expand": [step("INSTALLED_IN", "RAC", alias="x"), dict(step("CONNECTED_TO_PDU", "PDU", alias="x"), **{"from": "subject"})]}, "DUPLICATE_ALIAS"),
    ({**BASE, "expand": [step("INSTALLED_IN", "RAC", alias="subject")]}, "INVALID_ALIAS"),
    ({**BASE, "measures": [{"fn": "median", "field": "power_watts"}]}, "UNKNOWN_FUNCTION"),
    ({**BASE, "measures": [{"fn": "sum"}]}, "MISSING_FIELD"),
    ({**BASE, "measures": [{"fn": "sum", "field": "hostname"}]}, "FIELD_NOT_NUMERIC"),
    ({**BASE, "measures": [{"fn": "count", "alias": "ghost"}]}, "UNKNOWN_ALIAS"),
    ({**BASE, "measures": [{"name": "a", "fn": "count"}, {"name": "a", "fn": "count"}]}, "DUPLICATE_NAME"),
    ({**BASE, "group_by": [{"alias": S, "field": "positions"}], "measures": [{"fn": "count"}]}, "FIELD_TYPE_NOT_ALLOWED"),
    ({**BASE, "group_by": [S], "select": [{"alias": S, "field": "os"}]}, None),
    ({"from": {"entity": "PERSON"}, "expand": [step("ASSOCIATED_WITH", "MACHINE", alias="m")], "group_by": [S],
      "select": [{"alias": "m", "field": "os"}]}, "SELECT_NOT_GROUPED"),
    ({**BASE, "having": {"field": "x", "op": "eq", "value": 1}}, "HAVING_NEEDS_GROUPS"),
    ({**BASE, "order_by": [{"by": "nothing"}]}, "UNKNOWN_COLUMN"),
    ({**BASE, "limit": 0}, "INVALID_LIMIT"),
    ({**BASE, "limit": "5"}, "INVALID_LIMIT"),
    ({**BASE, "rank": True}, "RANK_NEEDS_ORDER"),
    ({**BASE, "distinct": "yes"}, "INVALID_FLAG"),
])
def test_invalid_specs_rejected_with_codes(mini, spec, code):
    got = codes(mini, spec)
    if code is None:
        assert got == []
    else:
        assert code in got, got


def test_invalid_spec_raises_before_execution(mini):
    with pytest.raises(SpecError) as ei:
        run(mini, {"from": {"entity": "MACHINE"}, "where": {"field": "zzz", "op": "eq", "value": 1}})
    assert ei.value.issues[0]["path"] == "/where/field"


def test_multiple_problems_reported_together(mini):
    r = validate(mini, {"from": {"entity": "MACHINE"}, "where": {"field": "zzz", "op": "eq", "value": 1},
                        "measures": [{"fn": "sum", "field": "hostname"}], "limit": -1}, RESTRICTED)
    assert len(r["issues"]) >= 3


def test_condition_depth_and_size_limits(mini):
    node = {"field": "os", "op": "eq", "value": "linux"}
    for _ in range(12):
        node = {"op": "not", "conditions": [node]}
    assert "CONDITION_TOO_DEEP" in codes(mini, {**BASE, "where": node})
    wide = {"op": "or", "conditions": [{"field": "os", "op": "eq", "value": str(i)} for i in range(70)]}
    assert "TOO_MANY_CONDITIONS" in codes(mini, {**BASE, "where": wide})


def test_unrecorded_attribute_error_explains_why(real):
    r = validate(real, {"from": {"entity": "MCB"}, "where": {"field": "rating", "op": "gt", "value": 10}}, RESTRICTED)
    assert not r["valid"] and "contains no values" in r["issues"][0]["hint"]
    r = validate(real, {"from": {"entity": "UPS"}, "measures": [{"fn": "sum", "field": "capacity"}]}, RESTRICTED)
    assert "FIELD_NOT_FOUND" in [i["code"] for i in r["issues"]]


def test_query_too_large_guard(mini, monkeypatch):
    from backend import config
    monkeypatch.setitem(config.LIMITS, "max_fact_rows", 5)
    with pytest.raises(SpecError) as ei:
        run(mini, {"from": {"entity": "PERSON"}, "expand": [step("ASSOCIATED_WITH", "MACHINE"), step("CONNECTED_TO_PDU", "PDU")]})
    assert ei.value.issues[0]["code"] == "QUERY_TOO_LARGE"


# ---------------------------------------------------------------- privacy
def test_contact_fields_masked_for_restricted_users(mini):
    spec = {"from": {"entity": "PERSON", "refs": ["Alice Rao"]},
            "select": [{"alias": S}, {"alias": S, "field": "email"}, {"alias": S, "field": "mobile_no"}]}
    r = run(mini, spec)
    assert r["rows"][0]["subject.email"] == "[restricted]" and r["rows"][0]["subject.mobile_no"] == "[restricted]"
    assert any(w["code"] == "CONTACT_FIELDS_MASKED" for w in r["warnings"])
    assert run(mini, spec, AUTHORISED)["rows"][0]["subject.email"] == "alice@example.org"


def test_empty_contact_value_stays_empty_not_masked(mini):
    r = run(mini, {"from": {"entity": "PERSON", "refs": ["Dan Nair"]}, "select": [{"alias": S, "field": "email"}]})
    assert r["rows"][0]["subject.email"] is None


@pytest.mark.parametrize("spec", [
    {"from": {"entity": "PERSON"}, "where": {"field": "email", "op": "contains", "value": "alice"}},
    {"from": {"entity": "PERSON"}, "group_by": [{"alias": S, "field": "mobile_no"}], "measures": [{"fn": "count"}]},
    {"from": {"entity": "PERSON"}, "select": [{"alias": S}], "order_by": [{"by": S}], "measures": []} if False else
    {"from": {"entity": "PERSON"}, "measures": [{"fn": "count_distinct", "field": "email"}]},
])
def test_contact_fields_cannot_be_probed_by_restricted_users(mini, spec):
    assert "FIELD_RESTRICTED" in codes(mini, spec)
    assert codes(mini, spec, AUTHORISED) == []


def test_resolve_cannot_search_by_email_when_restricted(mini):
    assert resolve(mini, "alice@example.org", RESTRICTED)["status"] == "none"
    assert resolve(mini, "alice@example.org", AUTHORISED)["status"] == "unique"


# --------------------------------------------------------------- resolution
def test_resolve_by_every_identifier_type(mini):
    assert resolve(mini, "M105", RESTRICTED)["matches"][0]["id"] == "MACHINE0005"          # machine number
    assert resolve(mini, "MACHINE0005", RESTRICTED)["match_type"] == "id"                  # internal ID
    assert resolve(mini, "h5", RESTRICTED)["matches"][0]["display"] == "M105"              # hostname
    assert resolve(mini, "10.0.0.5", RESTRICTED)["matches"][0]["display"] == "M105"        # IP
    assert resolve(mini, "Alice Rao", RESTRICTED)["matches"][0]["id"] == "PERSON0001"      # name
    assert resolve(mini, "rac-b", RESTRICTED)["matches"][0]["id"] == "RAC002"              # case-insensitive


def test_ambiguous_names_are_reported_not_guessed(mini):
    r = resolve(mini, "Bob Iyer", RESTRICTED)
    assert r["status"] == "ambiguous" and [m["id"] for m in r["matches"]] == ["PERSON0002", "PERSON0004"]
    r = resolve(mini, "10.0.0.1", RESTRICTED)
    assert r["status"] == "ambiguous" and {m["display"] for m in r["matches"]} == {"M101", "M107"}


def test_partial_match_flagged_and_none(mini):
    r = resolve(mini, "Rao", RESTRICTED)
    assert r["status"] == "unique" and r["match_type"] == "partial"
    assert resolve(mini, "nobody", RESTRICTED)["status"] == "none"


def test_ambiguous_ref_stops_execution(mini):
    r = run(mini, {"from": {"entity": "PERSON", "refs": ["Bob Iyer"]}, "select": [{"alias": S}]})
    assert r["status"] == "ambiguous" and "rows" not in r
    assert [m["id"] for m in r["ambiguities"][0]["matches"]] == ["PERSON0002", "PERSON0004"]


def test_ambiguous_ref_with_explicit_ids_or_all(mini):
    one = run(mini, {"from": {"entity": "PERSON", "ids": ["PERSON0004"]}, "select": [{"alias": S}]})
    assert one["status"] == "ok" and one["rows"][0]["_refs"][S] == "PERSON0004"
    both = run(mini, {"from": {"entity": "PERSON", "refs": ["Bob Iyer"], "on_ambiguous": "all"}, "select": [{"alias": S}]})
    assert [r["_refs"][S] for r in both["rows"]] == ["PERSON0002", "PERSON0004"]


def test_unresolvable_ref_is_an_error(mini):
    with pytest.raises(SpecError) as ei:
        run(mini, {"from": {"entity": "MACHINE", "refs": ["M999"]}})
    assert ei.value.issues[0]["code"] == "ENTITY_NOT_RESOLVED"


def test_same_named_people_are_never_merged(real):
    r = run(real, {"from": {"entity": "PERSON"}, "where": {"field": "name", "op": "eq", "value": "Prof.Manivannan"},
                   "expand": [step("ASSOCIATED_WITH", "MACHINE", alias="m")], "group_by": [S],
                   "measures": [{"name": "n", "fn": "count", "alias": "m"}]})
    assert [(x["_refs"][S], x["n"]) for x in r["rows"]] == [("PERSON0004", 1), ("PERSON0005", 1)]   # M305 and M304 - NOT merged into one person with 2
