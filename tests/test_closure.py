"""Phase 7 : root_cause_5whys, generate_report, resources et prompts MCP."""

import asyncio

from client.mcp_session import MCPSession
from server import config
from server.tools import analysis, closure, evaluation, execution, planning
from server.tools.implementation import write_test_suite
from tests.test_execution import generated_cases, truth

WHYS = ["Le net est faux car l'heure 60 est refusée", "Le contrôle utilise >= au lieu de >",
        "Le développeur a mal lu la borne", "L'exigence ne disait pas « inclus » à l'origine",
        "Le Product Owner ne connaissait pas la règle légale"]


def test_rca_template_then_valid(monkeypatch):
    t = closure.root_cause_5whys("DEF-1")
    assert t["status"] == "template" and len(t["template"]["whys"]) == 5
    bad = closure.root_cause_5whys("DEF-1", whys=WHYS[:3])
    assert bad["status"] == "invalid"
    ok = closure.root_cause_5whys("DEF-1", whys=WHYS, effect="Plaintes des employés",
                                  failure_observed="Bulletin refusé pour 60 h", fault_location="hours.py:14",
                                  error_origin="User story ambiguë sur la borne", root_cause="Exigence ambiguë",
                                  corrective_actions=["Revue des exigences avec le PO"])
    assert ok["status"] == "valid" and ok["chain"]["erreur"].startswith("User story")
    assert execution.find_defect("DEF-1").error_origin.startswith("User story")


def test_full_report_from_previous_run_artifacts(monkeypatch):
    monkeypatch.setenv("TF_TARGET", str(truth.BUGGY))
    planning.describe_sut()
    analysis.check_requirement_quality()
    write_test_suite(generated_cases(), "gen")
    r = execution.execute()
    for t in r.tests:
        if t.outcome == "failed":
            execution.triage(t.nodeid, reruns=1)
            break
    execution.coverage_run()
    evaluation.mutation_run(["bonus"], max_mutants=8)
    evaluation.traceability()
    evaluation.exit_criteria("standard")
    out = closure.generate_report()
    text = (config.artifacts_dir() / "test_summary_report.md").read_text(encoding="utf-8")
    assert out["sections"] == 10 and out["decision"] == "NO-GO"
    for h in ["## 1. Objectifs", "## 4. Défauts", "## 6. Mutation", "## 9. Risque résiduel", "## 10. Recommandation"]:
        assert h in text
    assert "TF-001" in text and "principe 1" in text
    assert "est correct" not in text


def test_report_with_no_artifacts():
    out = closure.generate_report()
    assert "exécution" in out["missing_artifacts"]


def test_resources_and_prompts_over_mcp(tmp_path):
    async def go():
        async with MCPSession(trace_path=tmp_path / "t.jsonl", env={"TF_ARTIFACTS": str(tmp_path / "a")}) as s:
            req = await s.read_resource("req://REQ-004")
            allr = await s.read_resource("req://all")
            absent = await s.read_resource("artifact://defects")
            prompts = await s.list_prompts()
            return req, allr, absent, prompts

    req, allr, absent, prompts = asyncio.run(go())
    assert "1.25" in req and "US-001" in allr and "absent" in absent
    assert {"full_test_cycle", "retest_after_fix", "release_readiness"} <= set(prompts)
