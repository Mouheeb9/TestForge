"""Activité « Clôture » : analyse des causes racines (5 pourquoi) et rapport de synthèse des tests.

Principe 1 : le rapport n'affirme JAMAIS que le logiciel est correct ; il donne les défauts trouvés, les
mesures et le risque résiduel.
"""

from __future__ import annotations

import re
import time
from typing import Any

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field, ValidationError, field_validator

from server.models import load_json, load_requirements, save_json, save_text
from server.tools.execution import find_defect, load_defects, upsert_defect


class RootCauseAnalysis(BaseModel):
    defect_id: str
    whys: list[str] = Field(min_length=5, max_length=5, description="5 réponses successives à « pourquoi ? »")
    effect: str = Field(min_length=3, description="Effet : conséquence pour l'utilisateur / le métier")
    failure_observed: str = Field(min_length=3, description="Défaillance : comportement incorrect observé")
    fault_location: str = Field(min_length=3, description="Défaut : où est l'erreur dans le produit")
    error_origin: str = Field(min_length=3, description="Erreur : action humaine à l'origine du défaut")
    root_cause: str = Field(min_length=3)
    corrective_actions: list[str] = Field(min_length=1)

    @field_validator("whys")
    @classmethod
    def _non_empty(cls, v: list[str]) -> list[str]:
        if any(len(w.strip()) < 3 for w in v):
            raise ValueError("chaque « pourquoi » doit avoir une réponse")
        return v


def _template(defect_id: str) -> dict:
    d = find_defect(defect_id)
    failure = d.failure_observed if d else "<défaillance observée>"
    return {
        "defect_id": defect_id, "status": "template",
        "known": d.model_dump(mode="json") if d else None,
        "instructions": "Remplir les 5 pourquoi en partant de la défaillance, puis classer erreur -> défaut -> "
                        "défaillance -> effet (exemple du cours : user story ambiguë -> ligne de code fausse -> "
                        "salaires incorrects -> plaintes des employés). Rappeler l'outil avec tous les champs.",
        "template": {
            "whys": [f"Pourquoi 1 : pourquoi « {failure[:80]} » ?", "Pourquoi 2 : …", "Pourquoi 3 : …",
                     "Pourquoi 4 : …", "Pourquoi 5 (cause racine) : …"],
            "effect": "Effet (ex. plaintes des employés)",
            "failure_observed": "Défaillance (ex. paiements de salaire incorrects)",
            "fault_location": "Défaut (ex. hours.py : seuil mal codé) — à confirmer par le développeur",
            "error_origin": "Erreur humaine (ex. user story ambiguë, méconnaissance du Product Owner)",
            "root_cause": "Cause racine", "corrective_actions": ["Action corrective / préventive"],
        },
    }


def root_cause_5whys(defect_id: str, whys: list[str] | None = None, effect: str | None = None,
                     failure_observed: str | None = None, fault_location: str | None = None,
                     error_origin: str | None = None, root_cause: str | None = None,
                     corrective_actions: list[str] | None = None) -> dict:
    if not whys:
        return _template(defect_id)
    try:
        rca = RootCauseAnalysis(defect_id=defect_id, whys=whys, effect=effect or "",
                                failure_observed=failure_observed or "", fault_location=fault_location or "",
                                error_origin=error_origin or "", root_cause=root_cause or "",
                                corrective_actions=corrective_actions or [])
    except ValidationError as exc:
        return {"defect_id": defect_id, "status": "invalid",
                "errors": [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()]}
    save_json(f"rca/{defect_id}.json", rca)
    d = find_defect(defect_id)
    if d is not None:
        d.error_origin, d.fault_location = rca.error_origin, rca.fault_location
        d.failure_observed, d.effect = rca.failure_observed, rca.effect
        upsert_defect(d)
    return {"defect_id": defect_id, "status": "valid", "chain": {
        "erreur": rca.error_origin, "défaut": rca.fault_location, "défaillance": rca.failure_observed,
        "effet": rca.effect}, "root_cause": rca.root_cause, "saved": f"artifacts/rca/{defect_id}.json"}


# ======================================================================= rapport

_FORBIDDEN = re.compile(r"(logiciel|système|code|produit)\s+(est|sont)\s+(correct|sans (défaut|bug|erreur))|"
                        r"bug[- ]free|aucun défaut n'existe|exempt de (défaut|bug)", re.I)


def _pct(x: Any) -> str:
    return "n/a" if x is None else f"{x} %"


def generate_report(title: str = "Rapport de synthèse des tests — payroll-service",
                    objectives: str | None = None) -> dict:
    plan = load_json("test_plan.json")
    quality = load_json("requirement_quality.json")
    run = load_json("runs/latest.json")
    cov = load_json("coverage/latest.json")
    mut = load_json("mutation/latest.json")
    tr = load_json("traceability.json")
    ex = load_json("exit_criteria.json")
    defects = load_defects()
    reqs = load_requirements()
    produced = {k: v is not None for k, v in {"plan": plan, "qualité exigences": quality, "exécution": run,
                                               "couverture": cov, "mutation": mut, "traçabilité": tr,
                                               "critères de sortie": ex}.items()}
    L: list[str] = [f"# {title}", "", f"_Généré le {time.strftime('%Y-%m-%d %H:%M')} par TestForge._", ""]
    L += ["## 1. Objectifs", "", objectives or "Évaluer la qualité du service de paie, détecter des défauts et "
          "fournir les informations nécessaires à la décision de livraison.", ""]
    L += ["## 2. Périmètre", "", f"- Exigences : {len(reqs)} ({', '.join(r.id for r in reqs[:3])} … {reqs[-1].id})"]
    if plan:
        L += [f"- Profil de criticité : **{plan['profile']}** ; budget de tests : {plan['budget']}",
              f"- Zones à risque (hotspots) : {', '.join(plan['hotspots'])} — {plan['pareto']}"]
    L += [f"- Produits d'activité disponibles : {', '.join(k for k, v in produced.items() if v) or 'aucun'}", ""]
    L += ["## 3. Synthèse des mesures", "", "| Mesure | Valeur |", "|---|---|"]
    if run:
        L.append(f"| Tests exécutés | {run['passed'] + run['failed'] + run['errors'] + run['skipped']} "
                 f"(✔ {run['passed']} / ✘ {run['failed']} / erreurs {run['errors']}) |")
    L += [f"| Couverture lignes / branches | {_pct(cov and cov.get('line_pct'))} / "
          f"{_pct(cov and cov.get('branch_pct'))} |",
          f"| Score de mutation | {_pct(mut and mut.get('mutation_score'))}"
          + (f" ({mut['killed']}/{mut['mutants_run']} mutants tués)" if mut and 'killed' in mut else "") + " |",
          f"| Exigences couvertes | {_pct(tr and tr.get('req_coverage_pct'))} |",
          f"| Défauts ouverts (dont critiques) | {sum(d.status == 'open' for d in defects)} "
          f"({sum(d.status == 'open' and d.severity.value == 'critical' for d in defects)}) |", ""]
    L += ["## 4. Défauts", ""]
    if defects:
        L += ["| Id | Exigence | Sévérité | Statut | Défaillance observée | Origine (erreur) |", "|---|---|---|---|---|---|"]
        L += [f"| {d.id} | {d.req_id or ''} | {d.severity.value} | {d.status} | "
              f"{d.failure_observed[:90].replace('|', '/').replace(chr(10), ' ')} | {d.error_origin[:60] or 'à analyser'} |"
              for d in defects]
    else:
        L.append("Aucun défaut enregistré pendant ce cycle — ce qui ne prouve pas leur absence (principe 1).")
    L.append("")
    if cov:
        L += ["## 5. Couverture du code", "", "| Fichier | Lignes | Branches | Lignes non couvertes |", "|---|---|---|---|"]
        L += [f"| {f} | {v['line_pct']} % | {v['branch_pct']} % | {', '.join(map(str, v['missing_lines'][:12]))} |"
              for f, v in cov["files"].items()]
        L.append("")
    if mut and "survivors" in mut:
        L += ["## 6. Mutation (paradoxe du pesticide)", "",
              f"Score {mut['mutation_score']} % sur {mut['mutants_run']} mutants (échantillon seedé, graine "
              f"{mut['seed']}). Mutants survivants (tests manquants) :", ""]
        L += [f"- `{s['file']}:{s['line']}` {s['operator']} : `{s['original']}` → `{s['mutated']}`"
              for s in mut["survivors"][:15]]
        L.append("")
    if tr:
        L += ["## 7. Traçabilité exigences ↔ tests", "",
              f"Couverture des exigences : {tr['req_coverage_pct']} %. Non couvertes : "
              f"{', '.join(tr['not_covered']) or 'aucune'}. En échec : {', '.join(tr['failing']) or 'aucune'}.", "",
              "| Exigence | Criticité | Statut | Tests |", "|---|---|---|---|"]
        L += [f"| {r['req_id']} | {r['criticality']} | {r['status']} | {r['tests']} |" for r in tr["matrix"]]
        L.append("")
    if quality:
        L += ["## 8. Qualité des exigences (test statique)", "",
              f"Exigences à clarifier avant de tester : {', '.join(quality['flagged']) or 'aucune'}.", ""]
        for d in quality.get("details", [])[:6]:
            L.append(f"- **{d['req_id']}** (score {d['score']}) : " + "; ".join(d["questions_for_product_owner"][:3]))
        L.append("")
    L += ["## 9. Risque résiduel", ""]
    risks = []
    if tr and tr["not_covered"]:
        risks.append(f"exigences non testées : {', '.join(tr['not_covered'])}")
    if mut and mut.get("survived"):
        risks.append(f"{mut['survived']} mutants survivants : des défauts de ce type ne seraient pas détectés")
    if cov and cov.get("line_pct", 100) < 100:
        risks.append(f"{round(100 - cov['line_pct'], 1)} % des lignes jamais exécutées")
    if any(d.status == "open" for d in defects):
        risks.append(f"{sum(d.status == 'open' for d in defects)} défaut(s) ouvert(s)")
    if quality and quality.get("flagged"):
        risks.append("exigences ambiguës : risque de construire le mauvais système même si tous les tests passent "
                     "(principe 7)")
    L += [f"- {r}" for r in risks] or ["- non évalué (mesures manquantes)"]
    L += ["", "Les tests montrent la présence de défauts, pas leur absence (principe 1) : ce rapport ne garantit "
          "pas l'absence de défaut ; il quantifie la confiance obtenue.", ""]
    L += ["## 10. Recommandation", ""]
    if ex:
        L.append(f"Décision selon les critères de sortie (profil {ex['profile']}) : **{ex['decision']}** — "
                 f"{ex['rationale']}.")
        L += ["", "| Critère | Seuil | Mesuré | OK |", "|---|---|---|---|"]
        L += [f"| {c['criterion']} | {c['threshold']} | {c['actual']} | {'✔' if c['ok'] else '✘'} |"
              for c in ex["criteria"]]
    else:
        L.append("Critères de sortie non évalués : lancer exit_criteria_check avant de décider.")
    text = "\n".join(L) + "\n"
    if _FORBIDDEN.search(text):  # garde-fou principe 1
        raise RuntimeError("le rapport contient une affirmation d'absence de défaut (interdit, principe 1)")
    path = save_text("test_summary_report.md", text)
    return {"report_path": str(path), "sections": sum(1 for x in L if x.startswith("## ")),
            "decision": ex["decision"] if ex else None, "missing_artifacts": [k for k, v in produced.items() if not v]}


# ======================================================================== MCP


def register(mcp: FastMCP) -> None:
    @mcp.tool(name="root_cause_5whys")
    def _rca(defect_id: str, whys: list[str] | None = None, effect: str | None = None,
             failure_observed: str | None = None, fault_location: str | None = None,
             error_origin: str | None = None, root_cause: str | None = None,
             corrective_actions: list[str] | None = None) -> dict:
        """CLÔTURE — Analyse des causes racines par les « 5 pourquoi » + classification du cours
        erreur (humaine) -> défaut (dans le code) -> défaillance (observée) -> effet (utilisateur).

        Appel 1 avec seulement defect_id : renvoie le gabarit pré-rempli. Appel 2 avec les 5 whys et tous les
        champs : valide la structure et enregistre l'analyse (artifacts/rca/) et la chaîne dans le défaut.
        Utiliser QUAND triage_failure a conclu à un real_defect, ou pour un défaut du bug tracker.
        NE PAS utiliser pour un test fragile (flaky) ou un mauvais test (bad_test) ; ne corrige pas le code.
        Exemple : {"defect_id": "TF-001"}
        """
        return root_cause_5whys(defect_id, whys, effect, failure_observed, fault_location, error_origin,
                                root_cause, corrective_actions)

    @mcp.tool(name="generate_report")
    def _report(title: str = "Rapport de synthèse des tests — payroll-service", objectives: str | None = None) -> dict:
        """CLÔTURE — Produit artifacts/test_summary_report.md (rapport de synthèse du cours) à partir de TOUS
        les artefacts : objectifs, périmètre, mesures, défauts, couverture, mutation, traçabilité, qualité des
        exigences, risque résiduel, recommandation GO/NO-GO. N'écrit jamais « le logiciel est correct ».

        Utiliser QUAND le cycle est terminé (en dernier), après exit_criteria_check.
        NE PAS utiliser pour obtenir des mesures (il ne fait que lire les artefacts existants).
        Exemple : {}
        """
        return generate_report(title, objectives)
