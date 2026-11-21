"""Les 5 agents : un prompt système + une liste d'outils autorisés chacun, et la boucle tool-use commune.

Garde-fous : un agent ne peut appeler que ses outils (filtrage côté client, en plus du serveur qui n'expose
aucun outil d'écriture dans sut/) ; budget global d'appels ; chaque appel est journalisé (logs/trace.jsonl).
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

from client.llm import LLMClient, ToolCall, Usage
from client.mcp_session import MCPSession

COMMON = (
    "Tu fais partie d'une équipe de test logiciel qui suit le processus ISTQB (planification, analyse, "
    "conception, implémentation, exécution, évaluation des critères de sortie, clôture). Le système sous test "
    "(SUT) est un service de paie Python `payroll_service`, en LECTURE SEULE : tu ne modifies jamais son code "
    "et tu ne le corriges pas (tester ≠ déboguer). Choisis chaque outil d'après sa DESCRIPTION (quand l'utiliser "
    "/ quand ne pas l'utiliser) et écris, avant chaque appel, UNE phrase qui explique pourquoi cet outil. "
    "N'affirme jamais que le logiciel est correct : les tests montrent la présence de défauts, pas leur absence. "
    "Termine par un court résumé factuel (chiffres issus des outils) de ce que tu as fait et trouvé."
)


@dataclass
class AgentSpec:
    name: str
    role: str
    tools: list[str]

    def system(self) -> str:
        return f"{COMMON}\n\nTon rôle : {self.name}. {self.role}"


PLANNER = AgentSpec("Planner", (
    "Transforme le besoin de l'utilisateur en objectif de test. Choisis la route parmi : new_story (nouvelle "
    "exigence/user story), fix_confirm (un défaut a été corrigé), tests_pass_check (« mes tests passent, suis-je "
    "tranquille ? »), where_to_test (priorités), release (« on livre, suis-je prêt ? »), failure (un test "
    "échoue), full_cycle (cycle complet). Choisis le profil de criticité (low/standard/critical). Utilise "
    "assess_risk si les priorités comptent. Ta DERNIÈRE ligne doit être un JSON : "
    '{"route": "...", "profile": "...", "defect_id": null, "objective": "..."}'),
    ["assess_risk", "describe_sut"])

ANALYST = AgentSpec("Analyst", (
    "Analyse les exigences AVANT de tester (principe 3 : tester tôt). Vérifie leur qualité avec "
    "check_requirement_quality ; si une exigence ou user story est ambiguë, arrête-toi et liste les questions à "
    "poser au Product Owner. Sinon, extrais les conditions de test avec extract_test_conditions."),
    ["check_requirement_quality", "extract_test_conditions"])

DESIGNER = AgentSpec("Designer", (
    "Conçois des cas de test à partir des conditions de test et du TEXTE des exigences (seule source des "
    "résultats attendus ; boîte noire). Choisis la technique adaptée : valeurs limites pour les intervalles et "
    "seuils, partitions d'équivalence pour les classes, table de décision pour les règles combinées, pairwise "
    "pour les combinaisons de paramètres, propriétés pour les invariants. Utilise describe_sut pour connaître "
    "les fonctions cibles. Écris ensuite les cas avec write_test_suite (chaque cas lié à ses REQ-id ; "
    "append=true pour compléter une suite existante)."),
    ["describe_sut", "generate_boundary_values", "generate_equivalence_classes", "generate_decision_table",
     "generate_pairwise", "generate_property_tests", "write_test_suite"])

RUNNER = AgentSpec("Runner", (
    "Exécute et mesure : run_tests, run_coverage, mutation_score ; trie chaque test rouge avec triage_failure "
    "avant de parler de défaut ; après un correctif : confirm_fix puis run_regression."),
    ["run_tests", "run_coverage", "run_regression", "confirm_fix", "triage_failure", "mutation_score"])

CRITIC = AgentSpec("Critic", (
    "Tu es indépendant du Designer (indépendance du testeur) : cherche les trous du travail réalisé. Vérifie la "
    "traçabilité (exigences non couvertes, tests orphelins), le score de mutation (survivants = tests "
    "manquants, paradoxe du pesticide), puis décide avec exit_criteria_check. En clôture : root_cause_5whys pour "
    "les vrais défauts et generate_report."),
    ["traceability_matrix", "mutation_score", "exit_criteria_check", "root_cause_5whys", "generate_report"])

AGENTS = {a.name: a for a in (PLANNER, ANALYST, DESIGNER, RUNNER, CRITIC)}


@dataclass
class Budget:
    max_calls: int = 25
    used: int = 0

    @property
    def left(self) -> int:
        return self.max_calls - self.used


@dataclass
class AgentResult:
    agent: str
    text: str
    calls: list[dict[str, Any]] = field(default_factory=list)
    stopped: str = "end_turn"


MAX_RESULT_CHARS = 6000  # au-delà, on renvoie un résumé (le détail est dans artifacts/ et les resources)


def _compact(result: Any) -> str:
    s = json.dumps(result, ensure_ascii=False, default=str)
    if len(s) <= MAX_RESULT_CHARS:
        return s
    if isinstance(result, dict):
        small = {k: (v if len(json.dumps(v, ensure_ascii=False, default=str)) < 1500 else "<tronqué : voir artifacts/>")
                 for k, v in result.items()}
        s = json.dumps(small, ensure_ascii=False, default=str)
    return s[:MAX_RESULT_CHARS]


async def run_agent(spec: AgentSpec, task: str, session: MCPSession, llm: LLMClient, budget: Budget,
                    usage: Usage, max_turns: int = 12, log: list[dict] | None = None) -> AgentResult:
    tools = session.anthropic_tools(spec.tools)
    messages: list[dict[str, Any]] = [{"role": "user", "content": task}]
    res = AgentResult(spec.name, "")
    for _ in range(max_turns):
        r = await llm.step(spec.system(), messages, tools, agent=spec.name)
        usage.add(r)
        messages.append(r.assistant_message)
        if r.text:
            res.text = r.text
        if not r.tool_calls:
            res.stopped = r.stop_reason
            break
        results: list[tuple[ToolCall, str, bool]] = []
        for call in r.tool_calls:
            if call.name not in spec.tools:
                results.append((call, json.dumps({"error": f"outil {call.name} non autorisé pour {spec.name}"}), True))
                continue
            if budget.left <= 0:
                results.append((call, json.dumps({"error": "budget d'appels d'outils épuisé"}), True))
                continue
            budget.used += 1
            t0 = time.perf_counter()
            try:
                out = await session.call(call.name, call.input, agent=spec.name)
                err = isinstance(out, dict) and set(out) == {"error"}
            except Exception as exc:  # erreur de transport : renvoyée au modèle
                out, err = {"error": str(exc)}, True
            res.calls.append({"agent": spec.name, "tool": call.name, "args": call.input, "is_error": err,
                              "duration_s": round(time.perf_counter() - t0, 3), "result": out})
            if log is not None:
                log.append(res.calls[-1])
            results.append((call, _compact(out), err))
        messages.extend(llm.tool_results_message(results))
        if budget.left <= 0:
            res.stopped = "budget"
            break
    else:
        res.stopped = "max_turns"
    return res
