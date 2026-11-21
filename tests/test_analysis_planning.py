"""Phase 6 : check_requirement_quality, extract_test_conditions, assess_risk, describe_sut."""

import shutil
import subprocess
import sys

import pytest

from server import config
from server.tools import analysis, planning
from tests.test_execution import truth

COURSE_STORY = ("En tant qu'employé, je veux que mon salaire soit calculé correctement à la fin du mois "
                "afin d'être payé comme il faut.")


def test_done_when_ambiguous_requirements_flagged():
    r = analysis.check_requirement_quality()
    assert set(r["flagged"]) == {"REQ-014", "REQ-015", "US-001"}
    assert all(r["scores"][f"REQ-{i:03d}"] >= 70 for i in range(1, 14))


def test_course_user_story():
    r = analysis.check_quality(COURSE_STORY)
    types = {i["type"] for i in r["issues"]}
    assert not r["testable"]
    assert {"vague_term", "not_measurable", "missing_acceptance_criteria"} <= types
    assert any("correct" in q for q in r["questions_for_product_owner"])


def test_clarified_story_is_testable():
    clarified = ("En tant qu'employé, je veux que mon net hebdomadaire soit égal au brut total moins 9.18 % de "
                 "cotisations moins l'impôt afin d'être payé selon la loi. Critères d'acceptation : étant donné "
                 "40 h à 20.00, quand le bulletin est calculé, alors le net vaut 692.58.")
    assert analysis.check_quality(clarified)["testable"]


@pytest.mark.parametrize("text", ["Le calcul doit être rapide.", "Gérer les primes, etc.",
                                  "The page must load fast."])
def test_vague_examples(text):
    assert not analysis.check_quality(text)["testable"]


def test_extract_conditions():
    r = analysis.extract_test_conditions(["REQ-001", "REQ-004", "REQ-008", "REQ-015"])
    by_req = {}
    for c in r["conditions"]:
        by_req.setdefault(c["req_id"], []).append(c)
    assert any(c["technique_hint"] == "boundary" and "[0, 60]" in c["description"] for c in by_req["REQ-001"])
    assert any("41" in c["description"] for c in by_req["REQ-004"])
    assert {c["technique_hint"] for c in by_req["REQ-008"]} >= {"equivalence", "decision_table"}
    assert [b["req_id"] for b in r["blocked_requirements"]] == ["REQ-015"]
    assert all(c["priority"] == 1 for c in by_req["REQ-001"])  # critique


def test_extract_all_covers_every_testable_requirement():
    r = analysis.extract_test_conditions()
    assert {c["req_id"] for c in r["conditions"]} == {f"REQ-{i:03d}" for i in range(1, 14)}


def test_assess_risk_done_when(tmp_path, monkeypatch):
    if not (truth.WORK / ".git").exists():
        subprocess.run([sys.executable, str(config.sut_dir() / "scripts" / "make_history.py")], check=True)
    dst = tmp_path / "work"
    shutil.copytree(truth.WORK, dst)
    monkeypatch.setenv("TF_TARGET", str(dst))
    r = planning.assess_risk(budget=50)
    assert [m["module"] for m in r["modules"][:2]] == ["payroll_service/hours.py", "payroll_service/tax.py"]
    assert sum(m["test_budget"] for m in r["modules"]) == 50
    assert r["modules"][0]["test_budget"] > r["modules"][-1]["test_budget"]
    assert (config.artifacts_dir() / "test_plan.md").exists()


def test_describe_sut_black_box():
    r = planning.describe_sut()
    targets = {f["target"] for f in r["functions"]}
    assert "payroll_service.hours.gross_pay" in targets and "payroll_service.payslip.payslip" in targets
    assert not any("calc." in t for t in targets)
