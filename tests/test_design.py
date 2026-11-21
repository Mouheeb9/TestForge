import itertools

import pytest

from server.tools.design import (
    generate_boundary_values,
    generate_decision_table,
    generate_equivalence_classes,
    generate_pairwise,
    generate_property_tests,
    pair_coverage,
)


# ------------------------------------------------------------------ boundary
def test_boundary_hours_done_when():
    r = generate_boundary_values("int", 0, 60, name="hours")
    assert r["list"] == [-1, 0, 1, 59, 60, 61]
    assert [v["valid"] for v in r["values"]] == [False, True, True, True, True, False]


def test_boundary_float_with_step():
    assert generate_boundary_values("float", 10, 500, step=0.01)["list"] == [9.99, 10.0, 10.01, 499.99, 500.0, 500.01]


def test_boundary_string_lengths_and_dedup():
    r = generate_boundary_values("string", 0, 2)
    assert [len(v) for v in r["list"]] == [0, 1, 2, 3]  # len -1 impossible, min+1 == max-1 dédoublonné


def test_boundary_dates():
    r = generate_boundary_values("date", "2026-01-01", "2026-12-31")
    assert r["list"][0] == "2025-12-31" and r["list"][-1] == "2027-01-01"


def test_boundary_errors():
    with pytest.raises(ValueError):
        generate_boundary_values("int", 5, 1)
    with pytest.raises(ValueError):
        generate_boundary_values("complex", 0, 1)


# ---------------------------------------------------------------- equivalence
def test_equivalence_numeric_with_partitions():
    r = generate_equivalence_classes("years", "int", 0, 50, partitions=[
        {"name": "<2", "min": 0, "max": 1}, {"name": "2-4", "min": 2, "max": 4},
        {"name": "5-9", "min": 5, "max": 9}, {"name": ">=10", "min": 10, "max": 50}])
    valid = [c for c in r["classes"] if c["valid"]]
    assert [c["representative"] for c in valid] == [0, 3, 7, 30]
    invalid = {c["name"]: c["representative"] for c in r["classes"] if not c["valid"]}
    assert invalid["trop_petit"] < 0 and invalid["trop_grand"] > 50
    assert invalid["type_invalide"] == "abc" and invalid["absent"] is None


def test_equivalence_enum_and_string():
    r = generate_equivalence_classes("profile", "enum", values=["low", "standard", "critical"])
    assert r["valid"] == 3 and r["invalid"] == 2
    s = generate_equivalence_classes("name", "string", 1, 10)
    assert {c["name"] for c in s["classes"]} == {"longueur_valide", "trop_court", "trop_long", "absent"}


# ---------------------------------------------------------------- decision table
OVERTIME = dict(
    conditions=[{"name": "over40"}, {"name": "over48"}],
    rules=[{"when": {"over40": False, "over48": False}, "then": "normal"},
           {"when": {"over40": True, "over48": False}, "then": "maj25"},
           {"when": {"over40": True, "over48": True}, "then": "maj50"}],
    default_action="impossible",
)


def test_decision_table_full_and_uncovered():
    r = generate_decision_table(**OVERTIME)
    assert r["full_size"] == 4
    assert r["uncovered_by_rules"] == 1  # over40=False, over48=True : combinaison impossible détectée
    assert len(r["minimal_cases"]) == 4


def test_decision_table_reduction():
    r = generate_decision_table(
        conditions=[{"name": "a"}, {"name": "b"}, {"name": "c"}],
        rules=[{"when": {"a": True}, "then": "X"}], default_action="Y")
    assert r["full_size"] == 8
    conds = sorted((x["conditions"]["a"], x["conditions"]["b"], x["conditions"]["c"], x["action"])
                   for x in r["reduced_rules"])
    assert conds == [(False, "-", "-", "Y"), (True, "-", "-", "X")]


def test_decision_table_conflict():
    r = generate_decision_table([{"name": "a"}], [{"when": {"a": True}, "then": "X"},
                                                  {"when": {"a": True}, "then": "Z"}])
    assert len(r["conflicts"]) == 1


# -------------------------------------------------------------------- pairwise
def test_pairwise_done_when_4_params():
    params = {"hours": [0, 40, 45, 60], "rate": [10, 20, 500], "years": [0, 2, 5, 10], "profile": ["a", "b"]}
    r = generate_pairwise(params)
    assert pair_coverage(params, r["cases"]) == 1.0
    assert r["n_cases"] < r["cartesian_size"] == 96
    assert r["n_cases"] <= 20


def test_pairwise_binary_params():
    params = {f"p{i}": [0, 1] for i in range(6)}
    r = generate_pairwise(params)
    assert pair_coverage(params, r["cases"]) == 1.0 and r["n_cases"] <= 10


def test_pairwise_deterministic():
    p = {"a": [1, 2, 3], "b": ["x", "y"], "c": [True, False]}
    assert generate_pairwise(p) == generate_pairwise(p)


def test_pair_coverage_detects_missing():
    p = {"a": [1, 2], "b": [1, 2]}
    assert pair_coverage(p, [{"a": 1, "b": 1}]) == 0.25
    assert pair_coverage(p, [dict(zip("ab", c, strict=True)) for c in itertools.product([1, 2], [1, 2])]) == 1.0


# -------------------------------------------------------------------- property
def test_property_code_generation_and_execution(tmp_path, monkeypatch):
    r = generate_property_tests(
        "payroll_service.payslip.payslip",
        {"hours": {"type": "float", "min": 0, "max": 60}, "rate": {"type": "float", "min": 10, "max": 500},
         "years": {"type": "int", "min": 0, "max": 40}},
        ["result['net'] <= result['total_gross']", "result['contributions'] >= 0"],
        req_ids=["REQ-010"], max_examples=30)
    assert '@pytest.mark.req("REQ-010")' in r["code"]
    ns: dict = {}
    from server import config

    monkeypatch.syspath_prepend(str(config.sut_dir() / "reference"))
    exec(compile(r["code"], "gen", "exec"), ns)
    ns[r["test_name"]]()  # l'invariant tient sur la référence


@pytest.mark.parametrize("bad", ["__import__('os').system('x')", "result.__class__", "open('f')", "zzz > 0"])
def test_property_rejects_unsafe_invariants(bad):
    with pytest.raises(ValueError):
        generate_property_tests("m.f", {"x": {"type": "int", "min": 0, "max": 1}}, [bad])
