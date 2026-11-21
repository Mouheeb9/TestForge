import pytest
from pydantic import ValidationError

from server import config
from server.models import (
    Defect,
    Requirement,
    RunResult,
    TestCase,
    TestOutcome,
    load_json,
    load_requirements,
    parse_requirements,
    save_json,
)


def test_parse_requirements_format():
    reqs = parse_requirements("# titre\nREQ-001: [critical] Heures entre 0 et 60.\nblabla\nUS-001: Je veux X.\n")
    assert [r.id for r in reqs] == ["REQ-001", "US-001"]
    assert reqs[0].criticality == "critical" and reqs[0].text == "Heures entre 0 et 60."
    assert reqs[1].kind == "user_story" and reqs[1].criticality == "standard"


def test_project_requirements_file():
    reqs = load_requirements()
    ids = [r.id for r in reqs]
    assert ids[:15] == [f"REQ-{i:03d}" for i in range(1, 16)]
    assert "US-001" in ids


def test_requirement_id_validated():
    with pytest.raises(ValidationError):
        Requirement(id="R1", text="x")


def test_roundtrip_json():
    tc = TestCase(id="TC-1", req_ids=["REQ-001"], technique="boundary", target="payroll_service.hours.validate_hours",
                  inputs={"hours": 61}, expected={"raises": "ValueError"})
    save_json("cases.json", [tc])
    back = [TestCase(**d) for d in load_json("cases.json")]
    assert back == [tc]
    assert (config.artifacts_dir() / "cases.json").exists()


def test_defect_and_run_result():
    d = Defect(id="DEF-X", title="t", error_origin="US ambiguë", fault_location="hours.py:14",
               failure_observed="test rouge", severity="critical")
    assert Defect(**d.model_dump()) == d
    r = RunResult(suite="s", target="t", passed=2, failed=1, tests=[TestOutcome(nodeid="a", outcome="failed")])
    assert r.total == 3
    assert load_json("absent.json", default=[]) == []
