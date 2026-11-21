"""Phase 4 : write_test_suite, run_tests, run_coverage, run_regression, confirm_fix, triage_failure."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from server import config
from server.tools import design, execution
from server.tools.implementation import write_test_suite

sys.path.insert(0, str(config.sut_dir() / "scripts"))
import bugs as truth  # noqa: E402

H = "payroll_service.hours"


def generated_cases() -> list[dict]:
    """Suite construite AVEC les outils de conception ; oracles tirés du texte des exigences."""
    cases = []
    for v in design.generate_boundary_values("int", 0, 60, name="hours")["values"]:
        exp = v["value"] if v["valid"] else {"raises": "ValueError"}
        cases.append(dict(id=f"BV-H{v['value']}", req_ids=["REQ-001"], technique="boundary",
                          target=f"{H}.validate_hours", inputs={"hours": v["value"]}, expected=exp))
    for v in design.generate_boundary_values("float", 10, 500, step=0.01, name="rate")["values"]:
        exp = v["value"] if v["valid"] else {"raises": "ValueError"}
        cases.append(dict(id=f"BV-R{str(v['value']).replace('.', '_')}", req_ids=["REQ-002"], technique="boundary",
                          target=f"{H}.validate_rate", inputs={"rate": v["value"]}, expected=exp))
    for h, exp in [(40, 800), (41, 825), (48, 1000), (49, 1030)]:
        req = "REQ-003" if h <= 40 else ("REQ-004" if h <= 48 else "REQ-005")
        cases.append(dict(id=f"GP-{h}", req_ids=[req], technique="boundary", target=f"{H}.gross_pay",
                          inputs={"hours": h, "rate": 20}, expected=exp, tolerance=0.01))
    for y, rate in [(1, 0.0), (2, 0.02), (5, 0.05), (10, 0.10)]:
        cases.append(dict(id=f"SB-{y}", req_ids=["REQ-006"], technique="boundary",
                          target="payroll_service.bonus.seniority_bonus_rate", inputs={"years": y}, expected=rate))
    cases.append(dict(id="AH-0", req_ids=["REQ-011"], technique="boundary", target="payroll_service.payslip.average_hourly",
                      inputs={"net": 0, "hours": 0}, expected=0.0))
    return cases


@pytest.fixture
def suite():
    write_test_suite(generated_cases(), "gen")
    return config.artifacts_dir() / "tests"


def test_write_test_suite_traceability(suite):
    code = (suite / "test_gen.py").read_text(encoding="utf-8")
    assert '@pytest.mark.req("REQ-001")' in code and "Traçabilité : REQ-001" in code
    assert "with pytest.raises(ValueError)" in code


def test_write_rejects_name_collision():
    with pytest.raises(ValueError):
        write_test_suite([dict(id="A-1", target="a.b"), dict(id="A+1", target="a.b")])


def test_write_rejects_injection():
    with pytest.raises(ValueError):
        write_test_suite([dict(id="X", target="os.system('x')", inputs={})])
    with pytest.raises(ValueError):
        write_test_suite([dict(id="X", target="a.b", inputs={}, expected={"raises": "SystemExit"})])


def test_run_tests_no_false_positive_on_reference(suite, monkeypatch):
    monkeypatch.setenv("TF_TARGET", str(truth.REFERENCE))
    r = execution.execute()
    assert r.failed == 0 and r.errors == 0 and r.passed == len(generated_cases())
    assert all(t.req_ids for t in r.tests)


def test_run_tests_finds_failures_on_buggy(suite, monkeypatch):
    monkeypatch.setenv("TF_TARGET", str(truth.BUGGY))
    s = execution._summary(execution.execute())
    assert s["failed"] >= 5
    assert {"REQ-001", "REQ-002"} <= {q for f in s["failures"] for q in f["req_ids"]}


def test_generated_suite_finds_at_least_6_bugs(suite):
    from eval.truth import bug_detection

    r = bug_detection(suite)
    print(r["detected"])
    assert r["false_positives"] == []
    assert r["n_detected"] >= 6


def test_suite_in_sut_is_forbidden():
    with pytest.raises(ValueError):
        execution.resolve_suite("sut/golden")
    with pytest.raises(ValueError):
        execution.resolve_target("reference")


def test_coverage(suite, monkeypatch):
    monkeypatch.setenv("TF_TARGET", str(truth.REFERENCE))
    c = execution.coverage_run()
    assert 0 < c["line_pct"] <= 100
    assert "payroll_service/tax.py" in c["files"]
    assert c["files"]["payroll_service/tax.py"]["missing_lines"]  # tax jamais testé directement


@pytest.fixture
def work_copy(tmp_path, monkeypatch):
    if not (truth.WORK / ".git").exists():
        subprocess.run([sys.executable, str(config.sut_dir() / "scripts" / "make_history.py")], check=True)
    dst = tmp_path / "work"
    shutil.copytree(truth.WORK, dst)
    monkeypatch.setenv("TF_TARGET", str(dst))
    return dst


def _commit_fix(repo: Path, bug_id: str) -> None:
    truth.fix(repo, truth.get_bug(bug_id))
    git = ["git", "-c", "core.autocrlf=false", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(repo)]
    subprocess.run([*git, "commit", "-qam", f"fix {bug_id}"], check=True)


def test_confirm_fix_after_apply_fix(suite, work_copy):
    before = execution.confirm("DEF-1")
    assert before["verdict"] == "not_fixed"
    _commit_fix(work_copy, "DEF-1")
    after = execution.confirm("DEF-1")
    assert after["verdict"] == "confirmed_fixed", after
    assert execution.confirm("DEF-999")["verdict"] == "unknown_defect"


def test_regression_selects_impacted_tests(suite, work_copy):
    _commit_fix(work_copy, "DEF-5")  # bonus.py modifié
    r = execution.regression("HEAD~1", "HEAD")
    assert r["changed_modules"] == ["payroll_service.bonus"]
    assert 0 < r["tests_selected"] < r["tests_total"]
    sel = r["selected"]
    assert any("SB_" in n for n in sel) and "test_gen.py::test_AH_0" in sel  # payslip importe bonus
    assert not any("BV_H" in n or "GP_" in n for n in sel)  # hours.py n'est pas impacté
    assert r.get("regressions", []) == []
    assert "test_gen.py::test_SB_2" in r.get("fixed_since_base", [])  # le correctif est visible
    assert "test_gen.py::test_SB_10" in r.get("pre_existing_failures", [])  # DEF-6 toujours là


def test_triage_real_defect_and_bad_test(suite, monkeypatch):
    monkeypatch.setenv("TF_TARGET", str(truth.BUGGY))
    t = execution.triage("test_gen.py::test_BV_H60", reruns=2)
    assert t["verdict"] == "real_defect" and t["defect_id"].startswith("TF-")
    assert execution.find_defect(t["defect_id"]).req_id == "REQ-001"
    write_test_suite([dict(id="BAD", req_ids=["REQ-001"], target="payroll_service.hours.nope", inputs={},
                           expected=1)], "bad")
    b = execution.triage("test_bad.py::test_BAD", reruns=1)
    assert b["verdict"] == "bad_test"
    write_test_suite([dict(id="ORPH", target=f"{H}.validate_hours", inputs={"hours": 60}, expected=60)], "orph")
    assert execution.triage("test_orph.py::test_ORPH", reruns=1)["verdict"] == "bad_test"


def test_triage_flaky(monkeypatch):
    d = config.artifacts_dir() / "tests"
    d.mkdir(parents=True, exist_ok=True)
    counter = d / "count.txt"
    (d / "test_flaky.py").write_text(
        "import pathlib, pytest\n\n@pytest.mark.req('REQ-001')\ndef test_f():\n"
        f"    p = pathlib.Path(r'{counter}')\n    n = int(p.read_text()) if p.exists() else 0\n"
        "    p.write_text(str(n + 1))\n    assert n % 2 == 1\n", encoding="utf-8")
    assert execution.triage("test_flaky.py::test_f", reruns=3)["verdict"] == "flaky"
