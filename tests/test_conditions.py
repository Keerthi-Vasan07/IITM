"""Filters: every operator, AND / OR / NOT, nesting, missing values, case rules."""
import pytest

from conftest import S, col, run, step


def machines(ds, where):
    r = run(ds, {"from": {"entity": "MACHINE"}, "where": where, "select": [{"alias": S}]})
    assert r["status"] == "ok", r
    return col(r, S)


def f(field, op, value=None, **kw):
    d = {"field": field, "op": op}
    if value is not None:
        d["value"] = value
    d.update(kw)
    return d


def test_eq_string_case_insensitive_by_default(mini):
    assert machines(mini, f("hostname", "eq", "H1")) == ["M101"]


def test_eq_case_sensitive_option(mini):
    assert machines(mini, f("hostname", "eq", "H1", case_sensitive=True)) == []
    assert machines(mini, f("hostname", "eq", "h1", case_sensitive=True)) == ["M101"]


def test_eq_numeric_string_field(mini):
    assert machines(mini, f("memory_in_gb", "eq", 256)) == ["M101"]
    assert machines(mini, f("memory_in_gb", "eq", "256")) == ["M101"]


def test_ne_is_negation_of_eq_and_matches_nulls(mini):
    r = machines(mini, f("gpu_model", "ne", "NVIDIA A100"))
    assert "M101" not in r and "M106" not in r and "M104" in r      # M104 has empty gpu


def test_contains_and_starts_with(mini):
    assert machines(mini, f("gpu_model", "contains", "nvidia")) == ["M101", "M102", "M105", "M106"]
    assert machines(mini, f("gpu_model", "starts_with", "AMD")) == ["M103"]
    assert machines(mini, f("ip_address", "ends_with", ".6")) == ["M106"]


def test_greater_less_numeric(mini):
    assert machines(mini, f("memory_in_gb", "gt", 128)) == ["M101", "M103", "M106", "M107"]
    assert machines(mini, f("memory_in_gb", "gte", 128)) == ["M101", "M102", "M103", "M106", "M107"]
    assert machines(mini, f("memory_in_gb", "lt", 64)) == ["M108"]
    assert machines(mini, f("memory_in_gb", "lte", 64)) == ["M104", "M108"]


def test_non_numeric_value_never_matches_numeric_comparison(mini):
    # M105 has RAM 'n/a': it must not match > or < (and is not silently treated as 0)
    assert "M105" not in machines(mini, f("memory_in_gb", "gt", 0))
    assert "M105" not in machines(mini, f("memory_in_gb", "lt", 1e9))


def test_between_inclusive(mini):
    assert machines(mini, f("memory_in_gb", "between", [128, 256])) == ["M101", "M102", "M106", "M107"]


def test_in_and_not_in(mini):
    assert machines(mini, f("machine_number", "in", ["M101", "m103", "M999"])) == ["M101", "M103"]
    r = machines(mini, f("machine_number", "not_in", ["M101", "M102", "M103", "M104", "M105", "M106"]))
    assert r == ["M107", "M108"]


def test_is_null_and_is_not_null(mini):
    assert machines(mini, f("ip_address", "is_null")) == ["M104", "M108"]
    assert machines(mini, f("power_watts", "is_null")) == ["M104"]
    assert len(machines(mini, f("power_watts", "is_not_null"))) == 7


def test_list_field_contains(mini):
    assert machines(mini, f("positions", "contains", "P10")) == ["M106"]


def test_boolean_computed_field(real):
    r = run(real, {"from": {"entity": "MACHINE"}, "where": f("ip_address_valid", "eq", False),
                   "select": [{"alias": S}]})
    assert col(r, S) == ["M327", "M320"] or set(col(r, S)) == {"M327", "M320"}


def test_and_or_not(mini):
    a = f("memory_in_gb", "gt", 128)
    b = f("gpu_model", "contains", "NVIDIA")
    assert machines(mini, {"op": "and", "conditions": [a, b]}) == ["M101", "M106"]
    assert machines(mini, {"op": "or", "conditions": [f("machine_number", "eq", "M104"), f("machine_number", "eq", "M108")]}) == ["M104", "M108"]
    assert machines(mini, {"op": "not", "conditions": [{"op": "or", "conditions": [a, f("memory_in_gb", "is_null")]}]}) \
        == ["M102", "M104", "M105", "M108"]


def test_nested_groups(mini):
    where = {"op": "and", "conditions": [
        {"op": "or", "conditions": [f("machine_number", "eq", "M101"), f("machine_number", "eq", "M102"),
                                    f("machine_number", "eq", "M103")]},
        {"op": "not", "conditions": [f("memory_in_gb", "gt", 256)]}]}
    assert machines(mini, where) == ["M101", "M102"]


def test_relationship_exists_with_counts(mini):
    two_pdus = {"exists": {"path": [step("CONNECTED_TO_PDU", "PDU")], "min_count": 2}}
    assert machines(mini, two_pdus) == ["M101", "M106"]
    none = {"exists": {"path": [step("CONNECTED_TO_PDU", "PDU")], "max_count": 0}}
    assert machines(mini, none) == ["M108"]
    exactly_one = {"exists": {"path": [step("CONNECTED_TO_PDU", "PDU")], "min_count": 1, "max_count": 1}}
    assert machines(mini, exactly_one) == ["M102", "M103", "M104", "M105", "M107"]


def test_exists_with_step_filter_and_multi_level(mini):
    where = {"exists": {"path": [step("INSTALLED_IN", "RAC", filter=f("rac_name", "eq", "RAC-B"))]}}
    assert machines(mini, where) == ["M103", "M105", "M106"]
    deep = {"exists": {"path": [step("CONNECTED_TO_PDU", "PDU"), step("CONNECTED_TO_SOCKET", "SOCKET"),
                                step("CONNECTED_TO_UPS", "UPS")]}}
    assert machines(mini, deep) == ["M101", "M102", "M103", "M104", "M105", "M106", "M107"]


def test_exists_negated(mini):
    where = {"op": "not", "conditions": [{"exists": {"path": [step("ASSOCIATED_WITH", "PERSON", "reverse")]}}]}
    assert machines(mini, where) == ["M108"]


def test_empty_result_set(mini):
    r = run(mini, {"from": {"entity": "MACHINE"}, "where": f("memory_in_gb", "gt", 10_000), "select": [{"alias": S}]})
    assert r["status"] == "ok" and r["rows"] == [] and r["empty"] is True and r["page"]["total_rows"] == 0


def test_user_text_is_never_executed(mini):
    for payload in ["__import__('os').system('echo hi')", "'; DROP TABLE x; --", "${7*7}", "{{7*7}}"]:
        assert machines(mini, f("hostname", "eq", payload)) == []
        assert machines(mini, f("hostname", "contains", payload)) == []
