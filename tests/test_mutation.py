"""Phase 5 : mutateur AST, mutation_score, traceability_matrix, exit_criteria_check."""

import ast

import pytest

from server import config
from server.mutation.mutator import generate_mutants
from server.tools import evaluation, execution
from server.tools.implementation import write_test_suite
from tests.test_execution import generated_cases, truth

SRC = '''"""doc."""


def f(x: int, y: int = 3) -> int:
    """docstring 42."""
    if x < 10 and y >= 0:
        return x + 2
    return x * y
'''


def test_mutator_operators_and_skips():
    ms = generate_mutants(SRC, "m.py")
    ops = {m.operator.split()[0] for m in ms}
    assert ops == {"ROR", "AOR", "LCR", "CRP", "RET"}
    assert all("42" not in m.mutated for m in ms)  # docstring jamais mutée
    assert all(m.line >= 4 for m in ms)
    for m in ms:
        ast.parse(m.source)
        assert m.source != SRC and m.diff.startswith("---")
    lt = [m for m in ms if m.operator == "ROR < -> <="]
    assert lt and lt[0].mutated == "if x <= 10 and y >= 0:"


def test_mutator_on_sut_is_deterministic():
    src = (truth.REFERENCE / "payroll_service" / "hours.py").read_text(encoding="utf-8")
    a, b = generate_mutants(src, "hours.py"), generate_mutants(src, "hours.py")
    assert [m.id for m in a] == [m.id for m in b] and len(a) > 20


@pytest.fixture
def suite(monkeypatch):
    write_test_suite(generated_cases(), "gen")
    monkeypatch.setenv("TF_TARGET", str(truth.REFERENCE))
    return config.artifacts_dir() / "tests"


def test_mutation_score_end_to_end(suite):
    r = evaluation.mutation_run(["hours", "bonus"], max_mutants=25, seed=1)
    assert r["mutants_run"] == 25 and 0 < r["mutation_score"] < 100
    assert r["survivors"], "au moins un survivant attendu"
    s = r["survivors"][0]
    assert s["diff"].startswith("---") and s["line"] > 0 and s["operator"]
    assert (config.artifacts_dir() / "mutation" / "latest.json").exists()


def test_mutation_on_buggy_ignores_red_baseline(suite, monkeypatch):
    monkeypatch.setenv("TF_TARGET", str(truth.BUGGY))
    r = evaluation.mutation_run(["bonus"], max_mutants=10)
    assert r["baseline_red_tests"] > 0 and r["mutants_run"] == 10


def test_traceability_detects_uncovered(suite):
    execution.execute()
    r = evaluation.traceability()
    assert "REQ-015" in r["not_covered"]  # volontairement non couverte (heures de nuit)
    assert "REQ-007" in r["not_covered"]
    by = {row["req_id"]: row for row in r["matrix"]}
    assert by["REQ-001"]["status"] == "PASSING" and by["REQ-001"]["tests"] == 6
    assert (config.artifacts_dir() / "traceability.md").read_text(encoding="utf-8").startswith("# Matrice")


def test_traceability_failing_and_orphans(suite, monkeypatch):
    monkeypatch.setenv("TF_TARGET", str(truth.BUGGY))
    write_test_suite([dict(id="ORPH", target="payroll_service.hours.validate_hours", inputs={"hours": 1},
                           expected=1)], "orph")
    execution.execute()
    r = evaluation.traceability()
    assert "REQ-001" in r["failing"] and r["orphan_tests"] == ["test_orph.py::test_ORPH"]


def test_exit_criteria_profiles():
    assert evaluation.exit_criteria("low", {"line_coverage": 65})["decision"] == "GO"
    std = evaluation.exit_criteria("standard", {"line_coverage": 85, "mutation_score": 55, "req_coverage": 90,
                                                "failing_tests": 0})
    assert std["decision"] == "NO-GO" and "mutation_score" in std["rationale"]
    ok = {"line_coverage": 95, "mutation_score": 85, "req_coverage": 100, "failing_tests": 0}
    assert evaluation.exit_criteria("critical", ok)["decision"] == "GO"
    assert evaluation.exit_criteria("critical", ok | {"req_coverage": 93.3})["decision"] == "NO-GO"


def test_exit_criteria_missing_metrics():
    r = evaluation.exit_criteria("standard")
    assert r["decision"] == "NO-GO" and "line_coverage" in r["missing_metrics"]
