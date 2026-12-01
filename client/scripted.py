"""Politique « scripted » : testeur expert déterministe, un comportement par agent.

Rejoue une démarche réaliste via les VRAIS outils MCP (le choix des outils est codé en dur, pas les
résultats) : partitions d'équivalence d'abord, puis valeurs limites ciblées sur les modules où des mutants
survivent (boucle anti-pesticide). Les résultats attendus viennent de ``client/spec_oracle.py`` (modèle des
exigences). Sert de démo hors-ligne et de référence reproductible dans l'évaluation.
"""

from __future__ import annotations

import json
import re
from typing import Any

from client import spec_oracle as S

P = "payroll_service"
Call = tuple[str, dict[str, Any]]


# ------------------------------------------------------------------ utilitaires


def parse_history(messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    task = messages[0]["content"] if isinstance(messages[0]["content"], str) else ""
    pending: dict[str, dict[str, Any]] = {}
    hist: list[dict[str, Any]] = []
    for m in messages[1:]:
        content = m.get("content")
        if not isinstance(content, list):
            continue
        for b in content:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use":
                pending[b["id"]] = {"name": b["name"], "input": b["input"]}
            elif b.get("type") == "tool_result" and b.get("tool_use_id") in pending:
                h = pending.pop(b["tool_use_id"])
                try:
                    h["result"] = json.loads(b.get("content") or "null")
                except (json.JSONDecodeError, TypeError):
                    h["result"] = b.get("content")
                hist.append(h)
    return task, hist


def field(task: str, name: str) -> str:
    m = re.search(rf"^{name} : (.*)$", task, re.M)
    return m.group(1).strip() if m else ""


def done_names(hist: list[dict]) -> list[str]:
    return [h["name"] for h in hist]


def last(hist: list[dict], name: str) -> Any:
    for h in reversed(hist):
        if h["name"] == name:
            return h["result"]
    return None


def vid(v: Any) -> str:
    return str(v).replace("-", "m").replace(".", "_")


def case(cid: str, req: str | list[str], target: str, inputs: dict, expected: Any, tech: str,
         fld: str | None = None, tol: float | None = 0.01, desc: str = "") -> dict:
    return {"id": cid, "req_ids": [req] if isinstance(req, str) else req, "technique": tech,
            "target": f"{P}.{target}", "inputs": inputs, "expected": expected, "field": fld,
            "tolerance": tol if isinstance(expected, int | float) and not isinstance(expected, bool) else None,
            "description": desc}


# ------------------------------------------------------------------ Planner


def planner(task: str, hist: list[dict]) -> tuple[str, list[Call]]:
    m = re.search(r"Indice de routage \(mots-clés\) : (\{.*\})", task)
    guess = json.loads(m.group(1)) if m else {"route": "full_cycle", "profile": "standard"}
    if guess["route"] in ("where_to_test", "full_cycle", "release") and "assess_risk" not in done_names(hist):
        return ("La priorisation dépend du risque : assess_risk combine complexité, churn et criticité.",
                [("assess_risk", {"profile": guess.get("profile", "standard"), "budget": 50})])
    risk = last(hist, "assess_risk")
    extra = f"Hotspots : {', '.join(risk['hotspots'])}. {risk['pareto']}.\n" if isinstance(risk, dict) else ""
    return extra + json.dumps({k: guess.get(k) for k in ("route", "profile", "defect_id", "objective")},
                              ensure_ascii=False), []


# ------------------------------------------------------------------ Analyst

STORY_REQS = [f"REQ-{i:03d}" for i in range(1, 13)]


def analyst(task: str, hist: list[dict]) -> tuple[str, list[Call]]:
    m = re.search(r"USER STORY À ANALYSER : (.*)", task, re.S)
    story = m.group(1).strip() if m else None
    names = done_names(hist)
    if "check_requirement_quality" not in names:
        args = {"text": story} if story else {}
        return ("Test statique d'abord (principe 3) : check_requirement_quality détecte l'ambiguïté avant le code.",
                [("check_requirement_quality", args)])
    q = last(hist, "check_requirement_quality")
    if story and isinstance(q, dict) and not q.get("testable", True):
        qs = "\n".join(f"- {x}" for x in q.get("questions_for_product_owner", []))
        return (f"User story NON testable (score {q['score']}/100) : "
                f"{', '.join(i['type'] for i in q['issues'])}. Questions au Product Owner avant de tester :\n{qs}"), []
    if "extract_test_conditions" not in names:
        return ("Les exigences sont testables : extract_test_conditions déduit quoi tester et avec quelle technique.",
                [("extract_test_conditions", {"req_ids": STORY_REQS} if story else {})])
    c = last(hist, "extract_test_conditions")
    flagged = q.get("flagged", []) if isinstance(q, dict) else []
    n = c.get("n_conditions") if isinstance(c, dict) else "?"
    blocked = [b["req_id"] for b in c.get("blocked_requirements", [])] if isinstance(c, dict) else []
    return (f"{n} conditions de test extraites. Exigences bloquées (à clarifier) : {', '.join(blocked or flagged) or 'aucune'}.",
            [])


# ------------------------------------------------------------------ Designer

HOURS_PART = [{"name": "normales", "min": 0, "max": 40}, {"name": "sup25", "min": 40, "max": 48},
              {"name": "sup50", "min": 48, "max": 60}]
YEARS_PART = [{"name": "<2", "min": 0, "max": 1}, {"name": "2-4", "min": 2, "max": 4},
              {"name": "5-9", "min": 5, "max": 9}, {"name": ">=10", "min": 10, "max": 40}]
TAX_PART = [{"name": "t0", "min": 0, "max": 500}, {"name": "t15", "min": 500, "max": 1000},
            {"name": "t25", "min": 1000, "max": 2000}, {"name": "t35", "min": 2000, "max": 5000}]
OVERTIME_DT = {"conditions": [{"name": "plus_de_40h"}, {"name": "plus_de_48h"}],
               "rules": [{"when": {"plus_de_40h": False, "plus_de_48h": False}, "then": "normal"},
                         {"when": {"plus_de_40h": True, "plus_de_48h": False}, "then": "maj25"},
                         {"when": {"plus_de_40h": True, "plus_de_48h": True}, "then": "maj50"}],
               "default_action": "impossible"}


def _req_for_hours(h: float) -> str:
    return "REQ-003" if h <= 40 else "REQ-004" if h <= 48 else "REQ-005"


def initial_cases(hist: list[dict]) -> list[dict]:
    res = {h["input"].get("name"): h["result"] for h in hist if h["name"] == "generate_equivalence_classes"}
    cases: list[dict] = []
    for c in res["hours"]["classes"]:
        rep = c["representative"]
        if not isinstance(rep, int | float):
            continue  # type invalide / absent : comportement non spécifié par REQ-001
        exp = rep if S.hours_ok(rep) else S.RAISES
        cases.append(case(f"EQ-H-{vid(rep)}", "REQ-001", "hours.validate_hours", {"hours": rep}, exp, "equivalence"))
        if S.hours_ok(rep):
            cases.append(case(f"EQ-G-{vid(rep)}", _req_for_hours(rep), "hours.gross_pay", {"hours": rep, "rate": 20},
                              S.gross(rep, 20), "equivalence"))
    for c in res["rate"]["classes"]:
        rep = c["representative"]
        if isinstance(rep, int | float):
            cases.append(case(f"EQ-R-{vid(rep)}", "REQ-002", "hours.validate_rate", {"rate": rep},
                              rep if S.rate_ok(rep) else S.RAISES, "equivalence"))
    for c in res["years"]["classes"]:
        rep = c["representative"]
        if isinstance(rep, int) and not isinstance(rep, bool):
            exp = S.bonus_rate(rep) if rep >= 0 else S.RAISES
            cases.append(case(f"EQ-Y-{vid(rep)}", "REQ-006", "bonus.seniority_bonus_rate", {"years": rep}, exp,
                              "equivalence"))
    for c in res["taxable"]["classes"]:
        rep = c["representative"]
        if isinstance(rep, int | float) and c["valid"]:
            cases.append(case(f"EQ-T-{vid(rep)}", "REQ-008", "tax.income_tax", {"taxable": rep}, S.tax(rep),
                              "equivalence"))
            cases.append(case(f"EQ-C-{vid(rep)}", "REQ-007", "tax.social_contributions", {"gross": rep},
                              S.contributions(rep), "equivalence"))
    dt = next((h["result"] for h in hist if h["name"] == "generate_decision_table"), None)
    if dt:
        rep_h = {"normal": 30, "maj25": 44, "maj50": 54}
        for m in dt["minimal_cases"]:
            h = rep_h.get(m["expected_action"])
            if h is not None:
                cases.append(case(f"DT-{m['expected_action']}", _req_for_hours(h), "hours.gross_pay",
                                  {"hours": h, "rate": 15}, S.gross(h, 15), "decision_table",
                                  desc=f"règle {m['inputs']}"))
    for h, r, y in [(44, 20, 3), (45.5, 23.37, 7)]:
        slip = S.payslip(h, r, y)
        cases.append(case(f"EX-NET-{vid(h)}", "REQ-010", "payslip.net_pay", {"hours": h, "rate": r, "years": y},
                          slip["net"], "example", tol=0.005))
        cases.append(case(f"EX-SLIP-{vid(h)}", ["REQ-007", "REQ-012"], "payslip.payslip",
                          {"hours": h, "rate": r, "years": y}, slip["contributions"], "example", fld="contributions",
                          tol=0.005))
    return cases


def _bv(hist: list[dict], name: str) -> list[dict]:
    return next((h["result"]["values"] for h in hist if h["name"] == "generate_boundary_values"
                 and h["input"].get("name") == name), [])


def targeted_cases(files: set[str], hist: list[dict], loop: int) -> list[dict]:
    cases: list[dict] = []
    if "hours" in files:
        for v in _bv(hist, "hours"):
            x = v["value"]
            cases.append(case(f"BV-H-{vid(x)}", "REQ-001", "hours.validate_hours", {"hours": x},
                              x if S.hours_ok(x) else S.RAISES, "boundary"))
        for v in _bv(hist, "rate"):
            x = v["value"]
            cases.append(case(f"BV-R-{vid(x)}", "REQ-002", "hours.validate_rate", {"rate": x},
                              x if S.rate_ok(x) else S.RAISES, "boundary"))
        for v in _bv(hist, "overtime_hours"):
            x = v["value"]
            cases.append(case(f"BV-G-{vid(x)}", _req_for_hours(x), "hours.gross_pay", {"hours": x, "rate": 20},
                              S.gross(x, 20), "boundary"))
    if "bonus" in files:
        seen = set()
        for nm in ("years_2_4", "years_5_9"):
            for v in _bv(hist, nm):
                x = v["value"]
                if x in seen:
                    continue
                seen.add(x)
                cases.append(case(f"BV-Y-{vid(x)}", "REQ-006", "bonus.seniority_bonus_rate", {"years": x},
                                  S.bonus_rate(x), "boundary"))
        cases.append(case("BV-Y-m1", "REQ-006", "bonus.seniority_bonus_rate", {"years": -1}, S.RAISES, "boundary"))
    if "tax" in files:
        for v in _bv(hist, "gross_cap"):
            x = v["value"]
            if x >= 0:
                cases.append(case(f"BV-C-{vid(x)}", "REQ-007", "tax.social_contributions", {"gross": x},
                                  S.contributions(x), "boundary", tol=1e-6))
        for b in (500, 1000, 2000):
            for x in (b - 0.01, b, b + 0.01):
                cases.append(case(f"BV-T-{vid(round(x, 2))}", "REQ-008", "tax.income_tax", {"taxable": round(x, 2)},
                                  S.tax(round(x, 2)), "boundary", tol=1e-6))
        cases.append(case("BV-T-0", "REQ-008", "tax.income_tax", {"taxable": 0}, 0.0, "boundary"))
        cases.append(case("BV-T-m10", "REQ-008", "tax.income_tax", {"taxable": -10}, 0.0, "boundary"))
    if "money" in files:
        for v in _bv(hist, "half_cents"):
            x = v["value"]
            cases.append(case(f"BV-M-{vid(x)}", "REQ-009", "money.round_money", {"amount": x}, S.money(x), "boundary",
                              tol=0.0))
    if "payslip" in files:
        cases.append(case("BV-AH-0", "REQ-011", "payslip.average_hourly", {"net": 0, "hours": 0}, 0.0, "boundary"))
        cases.append(case("BV-SLIP-0h", "REQ-011", "payslip.payslip", {"hours": 0, "rate": 20, "years": 0}, 0.0,
                          "boundary", fld="net_hourly"))
        for h, r, y in [(60, 500, 10), (40, 10, 2)]:
            slip = S.payslip(h, r, y)
            for k in ("total_gross", "contributions", "income_tax", "net"):
                cases.append(case(f"BV-SLIP-{h}-{r}-{y}-{k}", ["REQ-010", "REQ-012"], "payslip.payslip",
                                  {"hours": h, "rate": r, "years": y}, slip[k], "boundary", fld=k, tol=0.005))
    if "api" in files:  # REQ-013 : contrat HTTP (partitions valide / invalide)
        ok = {"hours": 40, "rate": 20, "seniority_years": 0}
        cases.append(case("API-200", "REQ-013", "api.app", {"method": "POST", "path": "/payslip", "json": ok},
                          200, "equivalence", desc="entrée valide → 200"))
        cases.append(case("API-net", "REQ-013", "api.app", {"method": "POST", "path": "/payslip", "json": ok},
                          S.payslip(40, 20, 0)["net"], "equivalence", fld="net", tol=0.005,
                          desc="le JSON renvoyé contient le net du bulletin"))
        for cid, bad in (("API-422-h61", {"hours": 61, "rate": 20}), ("API-422-hm1", {"hours": -1, "rate": 20}),
                         ("API-422-r5", {"hours": 40, "rate": 5})):
            cases.append(case(cid, "REQ-013", "api.app", {"method": "POST", "path": "/payslip", "json": bad},
                              422, "equivalence", desc="entrée invalide → 422"))
    return cases


REQ_MODULE = {**{f"REQ-00{i}": "hours" for i in range(1, 6)}, "REQ-006": "bonus", "REQ-007": "tax",
              "REQ-008": "tax", "REQ-009": "money", "REQ-010": "payslip", "REQ-011": "payslip", "REQ-012": "payslip",
              "REQ-013": "api"}


def designer(task: str, hist: list[dict]) -> tuple[str, list[Call]]:
    names = done_names(hist)
    loop_m = re.search(r"BOUCLE ANTI-PESTICIDE (\d+)", task)
    if not loop_m:  # conception initiale : partitions d'équivalence + table de décision
        if "describe_sut" not in names:
            return "describe_sut donne les fonctions cibles (boîte noire).", [("describe_sut", {})]
        if "generate_equivalence_classes" not in names:
            return ("Les exigences découpent les entrées en classes (tranches d'heures, paliers, tranches d'impôt) : "
                    "partitions d'équivalence.", [
                        ("generate_equivalence_classes", {"name": "hours", "type": "float", "min": 0, "max": 60,
                                                          "partitions": HOURS_PART}),
                        ("generate_equivalence_classes", {"name": "rate", "type": "float", "min": 10, "max": 500}),
                        ("generate_equivalence_classes", {"name": "years", "type": "int", "min": 0, "max": 40,
                                                          "partitions": YEARS_PART}),
                        ("generate_equivalence_classes", {"name": "taxable", "type": "float", "min": 0, "max": 5000,
                                                          "partitions": TAX_PART})])
        if "generate_decision_table" not in names:
            return ("La majoration combine deux conditions (> 40 h, > 48 h) : table de décision.",
                    [("generate_decision_table", OVERTIME_DT)])
        if "write_test_suite" not in names:
            cases = initial_cases(hist)
            return (f"{len(cases)} cas prêts, chacun tracé vers son exigence : write_test_suite.",
                    [("write_test_suite", {"cases": cases, "suite_name": "generated"})])
        w = last(hist, "write_test_suite")
        return f"Suite écrite : {w.get('n_cases')} cas couvrant {', '.join(w.get('req_ids', []))}.", []

    loop = int(loop_m.group(1))
    files = set(re.findall(r"payroll_service/(\w+)\.py:\d+", task))
    unc = re.search(r"EXIGENCES NON COUVERTES : (.*)", task)
    for rid in re.findall(r"REQ-\d{3}", unc.group(1) if unc else ""):
        if rid in REQ_MODULE:
            files.add(REQ_MODULE[rid])
    gen: list[Call] = []
    want = {
        "hours": [{"kind": "int", "min": 0, "max": 60, "name": "hours"},
                  {"kind": "float", "min": 10, "max": 500, "step": 0.01, "name": "rate"},
                  {"kind": "int", "min": 40, "max": 48, "name": "overtime_hours"}],
        "bonus": [{"kind": "int", "min": 2, "max": 4, "name": "years_2_4"},
                  {"kind": "int", "min": 5, "max": 9, "name": "years_5_9"}],
        "tax": [{"kind": "float", "min": 0, "max": 2000, "step": 0.01, "name": "gross_cap"}],
        "money": [{"kind": "float", "min": 0.125, "max": 2.675, "step": 0.005, "name": "half_cents"}],
    }
    have = {h["input"].get("name") for h in hist if h["name"] == "generate_boundary_values"}
    for f in sorted(files):
        for args in want.get(f, []):
            if args["name"] not in have:
                gen.append(("generate_boundary_values", args))
    if gen:
        return (f"Les survivants sont des mutations de bornes/opérateurs dans {', '.join(sorted(files))} : "
                "valeurs limites ciblées.", gen)
    if "payslip" in files and "generate_property_tests" not in names and loop >= 1:
        return ("Les invariants du bulletin (net ≤ brut total, montants ≥ 0) se testent par propriétés.",
                [("generate_property_tests", {
                    "target": f"{P}.payslip.payslip",
                    "arguments": {"hours": {"type": "float", "min": 0, "max": 60},
                                  "rate": {"type": "float", "min": 10, "max": 500},
                                  "years": {"type": "int", "min": 0, "max": 40}},
                    "invariants": ["result['net'] <= result['total_gross']", "result['contributions'] >= 0",
                                   "result['income_tax'] >= 0", "result['net_hourly'] >= 0"],
                    "req_ids": ["REQ-010"], "max_examples": 60})])
    if "write_test_suite" not in names:
        cases = targeted_cases(files, hist, loop)
        prop = last(hist, "generate_property_tests")
        args: dict[str, Any] = {"cases": cases, "suite_name": "generated", "append": True}
        if isinstance(prop, dict) and "code" in prop:
            args["property_code"] = prop["code"]
        return f"{len(cases)} cas ciblés sur les survivants, ajoutés à la suite (append).", [("write_test_suite", args)]
    w = last(hist, "write_test_suite")
    return f"Suite complétée : {w.get('n_cases')} cas au total.", []


# ------------------------------------------------------------------ Runner


def runner(task: str, hist: list[dict]) -> tuple[str, list[Call]]:
    route, names = field(task, "ROUTE"), done_names(hist)
    defect = field(task, "DEFAUT")
    if route == "fix_confirm":
        if "confirm_fix" not in names:
            return "Test de confirmation : confirm_fix rejoue les tests du défaut.", [("confirm_fix", {"defect_id": defect})]
        c = last(hist, "confirm_fix")
        if c.get("verdict") == "confirmed_fixed" and "run_regression" not in names:
            return "Correctif confirmé ; run_regression vérifie les seuls tests impactés par le diff.", [
                ("run_regression", {"base_ref": "HEAD~1", "head_ref": "HEAD"})]
        r = last(hist, "run_regression")
        reg = f" Régression : {r.get('verdict')}." if isinstance(r, dict) else ""
        return f"Confirmation {defect} : {c.get('verdict')}.{reg}", []
    still_open = re.search(r"DEFAUTS OUVERTS : ([\w\-, ]+)", task)
    if route == "release" and still_open:
        confirmed = {h["input"].get("defect_id") for h in hist if h["name"] == "confirm_fix"}
        for d in re.findall(r"TF-\d{3}|DEF-\d+", still_open.group(1)):
            if d not in confirmed:
                return (f"Avant de livrer : test de confirmation du défaut ouvert {d}.",
                        [("confirm_fix", {"defect_id": d})])
    if "REMESURE" in task:
        if "run_tests" not in names:
            return "Réexécution de la suite complétée.", [("run_tests", {})]
        if "mutation_score" not in names:
            return "Re-mesure du score de mutation (même graine).", [("mutation_score", {"max_mutants": 40, "seed": 0})]
        m = last(hist, "mutation_score")
        rt = last(hist, "run_tests") or {}
        red = rt.get("failed", 0) + rt.get("errors", 0)
        found = (f" {red} test(s) ajouté(s) échouent : des bugs que la suite d'origine laissait passer."
                 if red else "")
        return f"Score de mutation après tests ciblés : {m.get('mutation_score')} %.{found}", []
    if "run_tests" not in names:
        return "Exécution de la suite : run_tests.", [("run_tests", {})]
    rt = last(hist, "run_tests")
    max_triage = 4 if route == "failure" else 2
    triaged = [h["input"]["nodeid"] for h in hist if h["name"] == "triage_failure"]
    if route != "tests_pass_check":
        named = re.search(r"(test_\w+\.py::\w+)", field(task, "BESOIN"))
        targets = [named.group(1)] if named else [f["nodeid"] for f in rt.get("failures", [])[:max_triage]]
        for nodeid in targets:
            if nodeid not in triaged:
                return (f"Un test rouge n'est pas encore un défaut : triage_failure sur {nodeid}.",
                        [("triage_failure", {"nodeid": nodeid, "reruns": 2})])
    if route in ("release", "full_cycle", "new_story") and "run_coverage" not in names:
        return "Couverture lignes/branches pour les critères de sortie.", [("run_coverage", {})]
    if route != "failure" and "mutation_score" not in names:
        return ("Tests verts ≠ tests efficaces : mutation_score mesure leur capacité à détecter des défauts.",
                [("mutation_score", {"max_mutants": 40, "seed": 0})])
    defects = [h["result"].get("defect_id") for h in hist if h["name"] == "triage_failure"
               and isinstance(h["result"], dict) and h["result"].get("verdict") == "real_defect"]
    m = last(hist, "mutation_score")
    if route == "tests_pass_check":
        return (f"Votre suite : {rt.get('passed')} tests verts, {rt.get('failed')} rouges. Mais elle ne détecte que "
                f"{m.get('mutation_score') if m else 'n/a'} % des mutants : verte ne veut pas dire efficace."), []
    conf = [f"{h['result'].get('defect_id')} {h['result'].get('verdict')}" for h in hist
            if h["name"] == "confirm_fix" and isinstance(h["result"], dict)]
    return ((f"Confirmations : {', '.join(conf)}. " if conf else "")
            + f"{rt.get('passed')} tests verts, {rt.get('failed')} rouges ; défauts confirmés : "
            f"{', '.join(defects) or 'aucun'} ; mutation : {m.get('mutation_score') if m else 'n/a'} %."), []


# ------------------------------------------------------------------ Critic


def critic(task: str, hist: list[dict]) -> tuple[str, list[Call]]:
    names, route, profile = done_names(hist), field(task, "ROUTE"), field(task, "PROFIL") or "standard"
    if "REVUE" in task:
        if "traceability_matrix" not in names:
            return "Revue indépendante : quelles exigences restent sans test ?", [("traceability_matrix", {})]
        t = last(hist, "traceability_matrix")
        return f"Exigences non couvertes : {', '.join(t.get('not_covered', [])) or 'aucune'}.", []
    if "traceability_matrix" not in names:
        return "Indépendance du testeur : je vérifie d'abord la traçabilité exigences ↔ tests.", [("traceability_matrix", {})]
    if "exit_criteria_check" not in names:
        return f"Décision GO/NO-GO selon le profil {profile}.", [("exit_criteria_check", {"profile": profile})]
    defects = re.findall(r"\bTF-\d{3}\b", task)
    if route in ("failure", "release", "full_cycle") and defects and "root_cause_5whys" not in names:
        return "Vrai défaut confirmé : gabarit des 5 pourquoi.", [("root_cause_5whys", {"defect_id": defects[0]})]
    rca = [h for h in hist if h["name"] == "root_cause_5whys"]
    if rca and len(rca) == 1 and isinstance(rca[0]["result"], dict) and rca[0]["result"].get("status") == "template":
        known = rca[0]["result"].get("known") or {}
        failure = known.get("failure_observed", "échec reproductible")[:160]
        req = known.get("req_id", "?")
        return ("Remplissage des 5 pourquoi (hypothèses à valider avec l'équipe).", [("root_cause_5whys", {
            "defect_id": defects[0],
            "whys": [f"Le test échoue : {failure}", f"Le comportement du SUT ne respecte pas {req}",
                     "La règle a été codée sans test aux bornes", "La revue n'a pas comparé le code au texte de "
                     f"{req}", "Exigence et critères d'acceptation non revus avec le Product Owner (hypothèse)"],
            "effect": "Bulletins de paie erronés : plaintes des employés",
            "failure_observed": failure, "fault_location": f"module lié à {req} (à localiser par le développeur)",
            "error_origin": "Erreur humaine lors de la traduction de l'exigence en code (hypothèse)",
            "root_cause": "Absence de revue des exigences et de tests aux limites",
            "corrective_actions": ["Ajouter les tests aux limites à la suite de régression",
                                   "Revue des exigences avec le Product Owner (test statique)"]})])
    if "generate_report" not in names:
        return "Clôture : rapport de synthèse des tests.", [("generate_report", {})]
    e = last(hist, "exit_criteria_check")
    t = last(hist, "traceability_matrix")
    return (f"Décision {e.get('decision')} ({profile}) : {e.get('rationale')}. Exigences non couvertes : "
            f"{', '.join(t.get('not_covered', [])) or 'aucune'}."), []


POLICIES = {"Planner": planner, "Analyst": analyst, "Designer": designer, "Runner": runner, "Critic": critic}


def next_action(agent: str, messages: list[dict[str, Any]], allowed: set[str]) -> tuple[str, list[Call]]:
    task, hist = parse_history(messages)
    text, calls = POLICIES[agent](task, hist)
    return text, [(n, a) for n, a in calls if n in allowed]
