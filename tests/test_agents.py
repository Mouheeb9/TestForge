"""Phase 8 : routage, garde-fous des agents, scénarios scripted de bout en bout."""

import asyncio

import pytest

from client.agents import ANALYST, Budget, run_agent
from client.llm import LLMClient, LLMResponse, ToolCall, Usage
from client.mcp_session import MCPSession
from client.orchestrator import classify_need, run_need


@pytest.mark.parametrize("need,route", [
    ("Voici une nouvelle user story", "new_story"),
    ("J'ai corrigé le bug DEF-3", "fix_confirm"),
    ("Mes tests passent tous, suis-je tranquille ?", "tests_pass_check"),
    ("Où tester en priorité ?", "where_to_test"),
    ("On livre vendredi, suis-je prêt ?", "release"),
    ("Le test test_x échoue", "failure"),
])
def test_classify_need(need, route):
    assert classify_need(need)["route"] == route


def test_classify_extracts_defect():
    assert classify_need("j'ai corrigé tf-001")["defect_id"] == "TF-001"


class Rogue(LLMClient):
    """Faux LLM qui tente un outil interdit puis s'arrête."""
    name = "rogue"

    def __init__(self):
        self.n = 0

    async def step(self, system, messages, tools, agent=""):
        self.n += 1
        if self.n == 1:
            c = [ToolCall("x1", "run_tests", {})]
            return LLMResponse("", c, "tool_use", {"role": "assistant", "content": [
                {"type": "tool_use", "id": "x1", "name": "run_tests", "input": {}}]})
        return LLMResponse("fin", [], "end_turn", {"role": "assistant", "content": "fin"})


def test_agent_cannot_use_tools_outside_its_role(tmp_path):
    async def go():
        async with MCPSession(trace_path=tmp_path / "t.jsonl", env={"TF_ARTIFACTS": str(tmp_path / "a")}) as s:
            assert {t["name"] for t in s.anthropic_tools(ANALYST.tools)} == set(ANALYST.tools)
            b = Budget(5)
            r = await run_agent(ANALYST, "x", s, Rogue(), b, Usage())
            return r, b

    r, b = asyncio.run(go())
    assert r.calls == [] and b.used == 0 and r.text == "fin"


def test_no_tool_writes_into_sut(tmp_path):
    async def go():
        async with MCPSession(trace_path=tmp_path / "t.jsonl", env={"TF_ARTIFACTS": str(tmp_path / "a")}) as s:
            return await s.call("write_test_suite", {"cases": [], "suite_name": "../../sut/x"})
    r = asyncio.run(go())
    from pathlib import Path
    written = Path(r["files"][0]).resolve()
    assert written.is_relative_to((tmp_path / "a").resolve())  # traversée de chemin neutralisée


def test_scenario_ambiguous_story_stops(tmp_path, monkeypatch):
    monkeypatch.setenv("TF_TRACE", str(tmp_path / "t.jsonl"))
    r = asyncio.run(run_need("Voici la user story du calcul de salaire", llm="scripted", verbose=False))
    assert r["route"] == "new_story" and r["blocked"] and r["tools_called"] == ["check_requirement_quality"]
    assert any("correct" in q for q in r["questions_for_product_owner"])


def test_scenario_new_story_then_release(tmp_path, monkeypatch):
    monkeypatch.setenv("TF_TRACE", str(tmp_path / "t.jsonl"))
    story = ("« En tant qu'employé, je veux que mon net soit égal au brut moins 9.18 % de cotisations moins l'impôt "
             "afin d'être payé selon la loi. Critères d'acceptation : étant donné 40 h à 20.00, alors le net vaut "
             "692.58. »")
    r = asyncio.run(run_need(f"Nouvelle user story : {story}", llm="scripted", verbose=False, max_calls=40))
    assert "write_test_suite" in r["tools_called"] and "triage_failure" in r["tools_called"]
    assert r["report_path"] and r["exit_decision"] == "NO-GO"
    assert r["calls"] <= 40
