"""Activité « Planification » : test basé sur le risque (principes 2 et 4) et description du SUT.

Score de risque d'un module = complexité cyclomatique (radon) × (1 + churn git) × poids de criticité
(criticité max des exigences citées dans le module) × (1 + part des commits de correction).
"""

from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from radon.complexity import cc_visit

from server.models import load_requirements, save_json, save_text
from server.tools.execution import PKG, resolve_target

CRIT_WEIGHT = {"low": 1.0, "standard": 2.0, "critical": 3.0}
TECHNIQUES = {
    "low": ["generate_equivalence_classes"],
    "standard": ["generate_equivalence_classes", "generate_boundary_values", "generate_decision_table"],
    "critical": ["generate_equivalence_classes", "generate_boundary_values", "generate_decision_table",
                 "generate_pairwise", "generate_property_tests", "mutation_score (boucle anti-pesticide)"],
}
EXCLUDED = {"__init__", "calc"}  # façade de ré-export, sans logique


def _git_stats(repo: Path, rel: str) -> tuple[int, int]:
    proc = subprocess.run(["git", "-C", str(repo), "log", "--format=%s", "--", rel], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        return 0, 0
    msgs = [m for m in proc.stdout.splitlines() if m.strip()]
    fixes = sum(bool(re.match(r"\s*fix", m, re.I)) for m in msgs)
    return len(msgs), fixes


def _allocate(budget: int, weights: list[float]) -> list[int]:
    total = sum(weights) or 1.0
    raw = [budget * w / total for w in weights]
    alloc = [int(x) for x in raw]
    for i in sorted(range(len(raw)), key=lambda i: raw[i] - alloc[i], reverse=True)[: budget - sum(alloc)]:
        alloc[i] += 1
    return alloc


def assess_risk(repo_path: str | None = None, profile: str = "standard", budget: int = 50) -> dict:
    tgt = resolve_target(repo_path)
    reqs = {r.id: r for r in load_requirements()}
    modules = []
    for f in sorted((tgt / PKG).glob("*.py")):
        if f.stem in EXCLUDED:
            continue
        src = f.read_text(encoding="utf-8")
        blocks = cc_visit(src)
        cc_total = sum(b.complexity for b in blocks)
        cc_max = max((b.complexity for b in blocks), default=0)
        rel = f"{PKG}/{f.name}"
        churn, fixes = _git_stats(tgt, rel)
        cited = sorted(set(re.findall(r"REQ-\d{3}", src)))
        crit = max((reqs[c].criticality for c in cited if c in reqs), key=lambda c: CRIT_WEIGHT[c], default="standard")
        raw = cc_total * (1 + churn) * CRIT_WEIGHT[crit] * (1 + fixes / (churn + 1))
        modules.append({"module": rel, "cyclomatic_total": cc_total, "cyclomatic_max": cc_max, "churn": churn,
                        "fix_commits": fixes, "requirements": cited, "criticality": crit, "_raw": raw})
    top = max((m["_raw"] for m in modules), default=1) or 1
    for m in modules:
        m["risk_score"] = round(100 * m.pop("_raw") / top, 1)
    modules.sort(key=lambda m: m["risk_score"], reverse=True)
    for m, n in zip(modules, _allocate(budget, [m["risk_score"] for m in modules]), strict=True):
        m["test_budget"] = n
    k = max(1, round(0.2 * len(modules)))  # Pareto : 20 % des modules
    hot = modules[: max(2, k)]
    share = round(100 * sum(m["test_budget"] for m in hot) / budget, 1) if budget else 0
    plan = {
        "profile": profile, "budget": budget, "modules": modules,
        "hotspots": [m["module"] for m in hot],
        "pareto": f"{len(hot)}/{len(modules)} modules concentrent {share} % du budget de tests",
        "suggested_techniques": TECHNIQUES.get(profile, TECHNIQUES["standard"]),
        "churn_available": any(m["churn"] for m in modules),
        "note": "principe 2 : tests exhaustifs impossibles -> effort priorisé ; principe 4 : regroupement des "
                "défauts dans les modules complexes et souvent modifiés",
    }
    save_json("test_plan.json", plan)
    md = [f"# Plan de test (profil {profile})", "", plan["pareto"], "",
          "| Module | Risque | CC | Churn | Fix | Criticité | Budget |", "|---|---|---|---|---|---|---|"]
    md += [f"| {m['module']} | {m['risk_score']} | {m['cyclomatic_total']} | {m['churn']} | {m['fix_commits']} | "
           f"{m['criticality']} | {m['test_budget']} |" for m in modules]
    md += ["", "Techniques : " + ", ".join(plan["suggested_techniques"])]
    save_text("test_plan.md", "\n".join(md) + "\n")
    return plan


def describe_sut(target: str | None = None) -> dict:
    """API publique du SUT : fonctions, signatures, docstrings (lecture seule, pas le corps des fonctions)."""
    tgt = resolve_target(target)
    out = []
    for f in sorted((tgt / PKG).glob("*.py")):
        if f.stem in EXCLUDED:
            continue
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
                args = ", ".join(a.arg + (f": {ast.unparse(a.annotation)}" if a.annotation else "")
                                 for a in node.args.args)
                ret = f" -> {ast.unparse(node.returns)}" if node.returns else ""
                out.append({"target": f"{PKG}.{f.stem}.{node.name}", "signature": f"{node.name}({args}){ret}",
                            "doc": (ast.get_docstring(node) or "").strip()})
    return {"package": PKG, "functions": out,
            "note": "boîte noire : les oracles doivent venir des exigences (requirements.md), pas du code"}


def register(mcp: FastMCP) -> None:
    @mcp.tool(name="assess_risk")
    def _risk(repo_path: str | None = None, profile: str = "standard", budget: int = 50) -> dict:
        """PLANIFICATION (test basé sur le risque, principes 2 et 4) — Classe les modules du SUT par risque :
        complexité cyclomatique (radon) × churn git × criticité des exigences × historique de correctifs.
        Répartit un budget de N tests (Pareto) et suggère les techniques selon le profil. Écrit le plan de
        test dans artifacts/test_plan.md.

        Utiliser QUAND on demande « où tester en priorité ? », en début de cycle complet, ou quand le budget de
        tests est limité.
        NE PAS utiliser pour exécuter ou mesurer des tests (run_tests, run_coverage).
        profile ∈ {low, standard, critical}. Exemple : {"profile": "critical", "budget": 40}
        """
        return assess_risk(repo_path, profile, budget)

    @mcp.tool(name="describe_sut")
    def _api(target: str | None = None) -> dict:
        """PLANIFICATION — Liste l'API publique du SUT (cible `target` des cas de test : module.fonction,
        signature, docstring) sans montrer l'implémentation (test boîte noire).

        Utiliser QUAND il faut connaître les fonctions à appeler avant d'écrire des cas (write_test_suite).
        NE PAS utiliser pour obtenir les résultats attendus : l'oracle vient des exigences.
        Exemple : {}
        """
        return describe_sut(target)
