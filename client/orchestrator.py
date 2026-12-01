"""Orchestrateur : machine à états Planner -> Analyst -> Designer -> Runner -> Critic.

Le Planner choisit la route d'après le besoin ; chaque route enchaîne les agents utiles. Le Critic peut
renvoyer au Designer (boucle anti-pesticide, 3 tours max) tant que le score de mutation est sous le seuil.
Arrêt : exit_criteria_check = GO, route terminée, ou budget d'appels épuisé.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any

from client.agents import AGENTS, AgentResult, AgentSpec, Budget, run_agent
from client.llm import LLMClient, Usage, make_llm
from client.mcp_session import MCPSession

ROUTES = ["new_story", "fix_confirm", "tests_pass_check", "where_to_test", "release", "failure", "full_cycle"]
MUTATION_TARGET = {"low": 50.0, "standard": 60.0, "critical": 80.0}


def classify_need(need: str) -> dict[str, Any]:
    """Classification par mots-clés : repli quand le Planner ne renvoie pas de JSON exploitable."""
    n = need.lower()
    defect = re.search(r"\b((?:DEF|TF)-\d+)\b", need, re.I)
    route = "full_cycle"
    if defect and re.search(r"corrig|fix|résolu|resolu", n):
        route = "fix_confirm"
    elif re.search(r"user story|exigence|en tant qu|nouvelle (story|fonctionnalit)", n):
        route = "new_story"
    elif re.search(r"(tests?|tout) (passent|passe|sont verts)|100 ?%|suis-je tranquille", n):
        route = "tests_pass_check"
    elif re.search(r"où tester|ou tester|priorit|par où commencer", n):
        route = "where_to_test"
    elif re.search(r"livr|release|prêt|pret|mise en prod|met en prod|production|no-go", n):
        route = "release"
    elif re.search(r"échoue|echoue|rouge|failing|test.*cass", n):
        route = "failure"
    profile = "critical" if re.search(r"critique|critical|paie|banc|santé", n) and route == "release" else "standard"
    return {"route": route, "profile": profile, "defect_id": defect.group(1).upper() if defect else None,
            "objective": need}


def _last_json(text: str) -> dict[str, Any] | None:
    for m in reversed(list(re.finditer(r"\{[^{}]*\}", text or ""))):
        try:
            d = json.loads(m.group(0))
        except json.JSONDecodeError:
            continue
        if d.get("route") in ROUTES:
            return d
    return None


def _story_text(need: str) -> str | None:
    m = re.search(r"[«\"“](.+?)[»\"”]", need, re.S)
    if m and len(m.group(1)) > 25:
        return m.group(1).strip()
    m = re.search(r"(en tant qu.+)$", need, re.I | re.S)
    return m.group(1).strip() if m else None


def _header(plan: dict[str, Any], need: str) -> str:
    return (f"BESOIN : {need}\nROUTE : {plan['route']}\nPROFIL : {plan['profile']}\n"
            f"DEFAUT : {plan.get('defect_id') or '-'}\n")


def _suite_size(log: list[dict]) -> int | None:
    """Nombre de cas de la suite après le dernier write_test_suite de ce besoin (None s'il n'y en a pas eu)."""
    sizes = [c["result"].get("n_cases") for c in log if c["tool"] == "write_test_suite"
             and isinstance(c["result"], dict)]
    return sizes[-1] if sizes else None


async def _survivors_brief(session: MCPSession, limit: int = 20) -> tuple[float | None, str]:
    raw = json.loads(await session.read_resource("artifact://mutation/latest"))
    if "mutation_score" not in raw:
        return None, ""
    lines = [f"- {s['file']}:{s['line']} [{s['operator']}] `{s['original']}` -> `{s['mutated']}`"
             for s in raw.get("survivors", [])[:limit]]
    return raw["mutation_score"], "\n".join(lines)


async def run_need(need: str, profile: str | None = None, llm: str | LLMClient | None = None,
                   max_calls: int = 25, env: dict[str, str] | None = None, verbose: bool = True,
                   run_id: str | None = None, pesticide: bool = True,
                   disabled_tools: set[str] | None = None) -> dict[str, Any]:
    """Traite un besoin. ``pesticide=False`` et ``disabled_tools`` servent aux ablations de l'évaluation."""
    model = llm if isinstance(llm, LLMClient) else make_llm(llm)
    budget, usage = Budget(max_calls), Usage()
    log: list[dict] = []
    transcript: list[AgentResult] = []
    t0 = time.perf_counter()

    def say(msg: str) -> None:
        if verbose:
            print(msg, flush=True)

    async with MCPSession(env=env, run_id=run_id) as s:

        async def agent(name: str, task: str, max_turns: int = 12) -> AgentResult:
            if budget.left <= 0:
                return AgentResult(name, "(budget épuisé)", stopped="budget")
            say(f"▶ {name}")
            spec = AGENTS[name]
            if disabled_tools:
                spec = AgentSpec(spec.name, spec.role, [x for x in spec.tools if x not in disabled_tools])
            r = await run_agent(spec, task, s, model, budget, usage, max_turns=max_turns, log=log)
            transcript.append(r)
            for c in r.calls:
                say(f"   · {c['tool']}{' ✘' if c['is_error'] else ''}")
            return r

        # 1. Planification
        guess = classify_need(need)
        p = await agent("Planner", f"BESOIN : {need}\nIndice de routage (mots-clés) : {json.dumps(guess)}",
                        max_turns=4)
        plan = _last_json(p.text) or guess
        plan.setdefault("defect_id", guess["defect_id"])
        if not plan.get("defect_id"):
            plan["defect_id"] = guess["defect_id"]
        if profile:
            plan["profile"] = profile
        plan["profile"] = plan.get("profile") if plan.get("profile") in MUTATION_TARGET else "standard"
        route = plan["route"]
        say(f"  route = {route}, profil = {plan['profile']}")
        h = _header(plan, need)
        outcome: dict[str, Any] = {"route": route, "profile": plan["profile"]}

        if route == "where_to_test":
            pass  # assess_risk déjà fait par le Planner

        if route in ("new_story", "full_cycle"):
            story = _story_text(need)
            if not story and route == "new_story" and re.search(r"user story|story", need, re.I):
                us = json.loads(await s.read_resource("req://US-001"))  # la user story du cours
                story = us.get("text")
            a = await agent("Analyst", h + (f"USER STORY À ANALYSER : {story}\n" if story else
                                            "Analyse toutes les exigences de requirements.md.\n"))
            blocked = _analysis_blocked(a, story)
            if blocked:
                outcome["blocked"] = True
                outcome["questions_for_product_owner"] = blocked
                say("  ⏸ exigence ambiguë : arrêt avant de tester (principe 3)")
            else:
                await agent("Designer", h + "Conditions et exigences issues de l'Analyst :\n" + a.text[:3000])

        if route in ("new_story", "full_cycle", "release", "tests_pass_check", "failure") and not outcome.get("blocked"):
            extra = ""
            if route == "release":  # avant une livraison : tester la confirmation des défauts encore ouverts
                ds = json.loads(await s.read_resource("artifact://defects"))
                still_open = [d["id"] for d in ds if isinstance(d, dict) and d.get("status") == "open"] \
                    if isinstance(ds, list) else []
                if still_open:
                    extra = (f"\nDEFAUTS OUVERTS : {', '.join(still_open)} (test de confirmation avec confirm_fix "
                             "avant la décision de livraison)")
            await agent("Runner", h + "Exécute et mesure la suite actuelle (artifacts/tests)." + extra)

        if route == "fix_confirm":
            await agent("Runner", h + f"Le défaut {plan.get('defect_id')} serait corrigé : test de confirmation puis "
                                      "de régression.")

        # Boucle anti-pesticide (principe 5)
        if pesticide and route in ("tests_pass_check", "full_cycle", "release") and not outcome.get("blocked"):
            target = MUTATION_TARGET[plan["profile"]]
            if route == "tests_pass_check":  # « suis-je tranquille ? » : on vise le seuil du profil critique
                target = max(target, MUTATION_TARGET["critical"])
            history = []
            for loop in range(3):
                score, brief = await _survivors_brief(s)
                if score is None:
                    break
                history.append(score)
                if score >= target or not brief or budget.left < 5:
                    break
                if len(history) >= 2 and history[-1] <= history[-2]:
                    say(f"  ■ stagnation du score ({score} %) : fin de la boucle")
                    break
                say(f"  ↻ boucle anti-pesticide {loop + 1} : mutation {score} % < {target} %")
                await agent("Critic", h + "REVUE (indépendance du testeur) : vérifie seulement la traçabilité "
                            "(traceability_matrix) pour repérer les exigences non couvertes. Ne clôture pas.",
                            max_turns=3)
                trace = json.loads(await s.read_resource("artifact://traceability"))
                uncovered = ", ".join(trace.get("not_covered", [])) or "aucune"
                before = _suite_size(log)
                await agent("Designer", h + f"BOUCLE ANTI-PESTICIDE {loop + 1}. Le Critic a trouvé des mutants "
                            f"survivants (score {score} %) et des exigences non couvertes. Écris des tests CIBLÉS "
                            f"qui tuent les survivants et couvrent ces exigences, en ajoutant (append=true) à la "
                            f"suite existante.\nEXIGENCES NON COUVERTES : {uncovered}\nSurvivants :\n{brief}")
                if before is not None and _suite_size(log) == before:
                    say("  ■ aucun nouveau test pertinent à ajouter : fin de la boucle")
                    break
                await agent("Runner", h + "REMESURE après ajout de tests ciblés : run_tests puis mutation_score.")
            if history:
                score, _ = await _survivors_brief(s)
                outcome["mutation_history"] = history + ([score] if score is not None and score != history[-1] else [])

        if route != "where_to_test" and not outcome.get("blocked"):
            found = sorted({c["result"]["defect_id"] for c in log if c["tool"] == "triage_failure"
                            and isinstance(c["result"], dict) and c["result"].get("verdict") == "real_defect"})
            c = await agent("Critic", h + f"Défauts confirmés par triage : {', '.join(found) or 'aucun'}\n"
                            "Évalue le travail (traçabilité, critères de sortie) puis clôture.")
            outcome["critic"] = c.text[-1500:]

        report = await s.read_resource("artifact://report")

    tools_called = [c["tool"] for c in log]
    last = "\n".join(f"[{r.agent}] {r.text.strip()[:600]}" for r in transcript if r.text.strip())
    exit_decision = next((c["result"].get("decision") for c in reversed(log)
                          if c["tool"] == "exit_criteria_check" and isinstance(c["result"], dict)), None)
    result = {
        "need": need, **outcome, "exit_decision": exit_decision, "tools_called": tools_called,
        "calls": len(tools_called), "budget": max_calls, "llm": model.name, "model": model.model,
        "input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens,
        "llm_requests": usage.requests, "cost_usd": model.cost_usd(usage),
        "duration_s": round(time.perf_counter() - t0, 1),
        "report_path": next((c["result"].get("report_path") for c in reversed(log) if c["tool"] == "generate_report"
                             and isinstance(c["result"], dict)), None) if not report.startswith("# Rapport absent")
        else None,
        "summary": last, "log": log,
    }
    return result


def _analysis_blocked(a: AgentResult, story: str | None) -> list[str] | None:
    """La route s'arrête si l'Analyst a jugé la user story (fournie) non testable."""
    for c in a.calls:
        if c["tool"] == "check_requirement_quality" and isinstance(c["result"], dict):
            r = c["result"]
            if "testable" in r and story and not r["testable"]:
                return r.get("questions_for_product_owner", [])
    return None
