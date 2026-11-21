"""Activité « Évaluation » : score de mutation (principe 5), traçabilité bidirectionnelle, critères de sortie."""

from __future__ import annotations

import ast
import random
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from server.models import load_json, load_requirements, save_json, save_text
from server.mutation.mutator import Mutant, generate_mutants
from server.runner import run_pytest
from server.tools.execution import (
    PKG,
    _rootdir_args,
    _suite_root,
    load_defects,
    resolve_suite,
    resolve_target,
)

DEFAULT_MODULES = ["hours", "bonus", "tax", "money", "payslip"]

# ===================================================================== mutation


def _normalize_modules(modules: list[str] | str | None) -> list[str]:
    if modules in (None, "", "all", ["all"]):
        return list(DEFAULT_MODULES)
    if isinstance(modules, str):
        modules = [m.strip() for m in modules.split(",")]
    out = []
    for m in modules:
        stem = Path(m.replace(".", "/") if not m.endswith(".py") else m).stem
        stem = stem.split("/")[-1]
        if stem not in DEFAULT_MODULES:
            raise ValueError(f"module inconnu : {m} (choisir parmi {DEFAULT_MODULES})")
        out.append(stem)
    return out


def _outcomes(data: dict) -> dict[str, str]:
    return {t["nodeid"]: t["outcome"] for t in data.get("tests", [])}


def mutation_run(modules: list[str] | str | None = None, suite_path: str | None = None, target: str | None = None,
                 max_mutants: int = 40, seed: int = 0, timeout_per_mutant: float = 20, workers: int = 4) -> dict:
    suite = resolve_suite(suite_path)
    tgt = resolve_target(target)
    mods = _normalize_modules(modules)
    paths = [str(suite)]
    extra = _rootdir_args(suite)
    baseline = _outcomes(run_pytest(paths, tgt, timeout=240, extra_args=extra))
    green = {n for n, o in baseline.items() if o == "passed"}
    if not green:
        return {"error": "aucun test vert sur la cible : la mutation n'a pas de sens (corriger/trier d'abord)",
                "baseline_tests": len(baseline)}

    # -x (arrêt au 1er échec) seulement si la base est entièrement verte : sinon un test déjà rouge masquerait
    # le test qui tue réellement le mutant.
    stop_first = ["-x"] if len(green) == len(baseline) else []
    all_mutants: list[Mutant] = []
    for m in mods:
        src = (tgt / PKG / f"{m}.py").read_text(encoding="utf-8")
        all_mutants += generate_mutants(src, f"{PKG}/{m}.py")
    sampled = all_mutants
    if len(all_mutants) > max_mutants:
        rng = random.Random(seed)
        sampled = sorted(rng.sample(all_mutants, max_mutants), key=lambda x: (x.file, x.line, x.id))

    def run_one(mut: Mutant) -> dict[str, Any]:
        with tempfile.TemporaryDirectory() as td:
            dst = Path(td) / "t"
            shutil.copytree(tgt / PKG, dst / PKG, ignore=shutil.ignore_patterns("__pycache__", ".git"))
            (dst / mut.file).write_text(mut.source, encoding="utf-8", newline="\n")
            data = run_pytest(paths, dst, timeout=timeout_per_mutant, extra_args=extra + stop_first)
        if data.get("_timeout"):
            return {"status": "timeout", "killers": []}
        out = _outcomes(data)
        killers = sorted(n for n in green if out.get(n, "passed") != "passed" and n in out)
        if data.get("_error"):
            return {"status": "killed", "killers": ["<collection error>"]}
        return {"status": "killed" if killers else "survived", "killers": killers[:3]}

    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        results = list(ex.map(run_one, sampled))

    rows = []
    for mut, res in zip(sampled, results, strict=True):
        rows.append(mut.public() | res)
    killed = sum(r["status"] in ("killed", "timeout") for r in rows)
    score = round(100 * killed / len(rows), 1) if rows else 0.0
    survivors = [r for r in rows if r["status"] == "survived"]
    per_module: dict[str, dict[str, int]] = {}
    for r in rows:
        pm = per_module.setdefault(r["file"], {"total": 0, "killed": 0})
        pm["total"] += 1
        pm["killed"] += r["status"] != "survived"
    result = {
        "mutation_score": score, "mutants_total_available": len(all_mutants), "mutants_run": len(rows),
        "killed": killed, "survived": len(survivors), "seed": seed, "modules": mods,
        "baseline_green_tests": len(green), "baseline_red_tests": len(baseline) - len(green),
        "per_module": {k: v | {"score": round(100 * v["killed"] / v["total"], 1)} for k, v in per_module.items()},
        "survivors": [{k: s[k] for k in ("id", "file", "line", "operator", "original", "mutated", "diff")}
                      for s in survivors],
    }
    save_json("mutation/latest.json", result)
    return result


# ================================================================= traçabilité


def scan_suite_reqs(suite: Path) -> dict[str, list[str]]:
    """Analyse statique : 'fichier::test' -> exigences (marqueurs @pytest.mark.req)."""
    root = _suite_root(suite)
    files = [suite] if suite.is_file() else sorted(suite.glob("test_*.py"))
    out: dict[str, list[str]] = {}
    for f in files:
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for node in tree.body:
            if not (isinstance(node, ast.FunctionDef) and node.name.startswith("test")):
                continue
            reqs = []
            for dec in node.decorator_list:
                if (isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute) and dec.func.attr == "req"):
                    reqs += [a.value for a in dec.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
            out[f"{f.relative_to(root).as_posix()}::{node.name}"] = reqs
    return out


def traceability(suite_path: str | None = None) -> dict:
    suite = resolve_suite(suite_path)
    reqs = load_requirements()
    known = {r.id for r in reqs}
    tests = scan_suite_reqs(suite)
    run = load_json("runs/latest.json", default=None)
    status: dict[str, str] = {}
    if run:
        for t in run.get("tests", []):
            base = t["nodeid"].split("[")[0]
            prev = status.get(base, "passed")
            status[base] = t["outcome"] if t["outcome"] != "passed" else prev
    rows = []
    for r in reqs:
        linked = sorted(n for n, rs in tests.items() if r.id in rs)
        statuses = [status.get(n, "not_run") for n in linked]
        if not linked:
            st = "NOT_COVERED"
        elif any(s in ("failed", "error") for s in statuses):
            st = "FAILING"
        elif all(s == "passed" for s in statuses):
            st = "PASSING"
        else:
            st = "NOT_RUN"
        rows.append({"req_id": r.id, "criticality": r.criticality, "status": st, "tests": len(linked),
                     "failing_tests": [n for n, s in zip(linked, statuses, strict=True) if s in ("failed", "error")],
                     "test_ids": linked[:10]})
    orphans = sorted(n for n, rs in tests.items() if not rs)
    dangling = sorted({q for rs in tests.values() for q in rs if q not in known})
    covered = [r for r in rows if r["status"] != "NOT_COVERED"]
    result = {
        "req_total": len(rows), "req_covered": len(covered),
        "req_coverage_pct": round(100 * len(covered) / len(rows), 1) if rows else 0.0,
        "not_covered": [r["req_id"] for r in rows if r["status"] == "NOT_COVERED"],
        "failing": [r["req_id"] for r in rows if r["status"] == "FAILING"],
        "orphan_tests": orphans, "unknown_req_refs": dangling, "matrix": rows,
        "tests_total": len(tests), "run_results_used": bool(run),
    }
    save_json("traceability.json", result)
    md = ["# Matrice de traçabilité exigences ↔ tests ↔ résultats", "",
          f"Couverture des exigences : **{result['req_coverage_pct']} %** ({len(covered)}/{len(rows)})", "",
          "| Exigence | Criticité | Statut | Nb tests | Tests en échec |", "|---|---|---|---|---|"]
    md += [f"| {r['req_id']} | {r['criticality']} | {r['status']} | {r['tests']} | "
           f"{', '.join(x.split('::')[-1] for x in r['failing_tests'][:4])} |" for r in rows]
    if orphans:
        md += ["", f"Tests orphelins (sans exigence) : {', '.join(orphans)}"]
    save_text("traceability.md", "\n".join(md) + "\n")
    return result


# ============================================================ critères de sortie

THRESHOLDS: dict[str, dict[str, float]] = {
    "low": {"line_coverage": 60},
    "standard": {"line_coverage": 80, "mutation_score": 60, "req_coverage": 80, "failing_tests": 0,
                 "open_critical_defects": 0},
    "critical": {"line_coverage": 90, "mutation_score": 80, "req_coverage": 100, "failing_tests": 0,
                 "open_critical_defects": 0},
}
_MAX_CRITERIA = {"failing_tests", "open_critical_defects"}


def collect_metrics() -> dict[str, float | None]:
    cov = load_json("coverage/latest.json")
    mut = load_json("mutation/latest.json")
    tr = load_json("traceability.json")
    run = load_json("runs/latest.json")
    defects = load_defects()
    return {
        "line_coverage": cov.get("line_pct") if cov else None,
        "branch_coverage": cov.get("branch_pct") if cov else None,
        "mutation_score": mut.get("mutation_score") if mut and "mutation_score" in mut else None,
        "req_coverage": tr.get("req_coverage_pct") if tr else None,
        "failing_tests": (run["failed"] + run["errors"]) if run else None,
        "open_critical_defects": sum(d.status == "open" and d.severity.value == "critical" for d in defects),
        "open_defects": sum(d.status == "open" for d in defects),
    }


def exit_criteria(profile: str = "standard", metrics: dict[str, float] | None = None) -> dict:
    if profile not in THRESHOLDS:
        raise ValueError("profile ∈ {low, standard, critical}")
    m = collect_metrics() | (metrics or {})
    criteria, missing = [], []
    for name, thr in THRESHOLDS[profile].items():
        actual = m.get(name)
        if actual is None:
            missing.append(name)
            criteria.append({"criterion": name, "threshold": thr, "actual": None, "ok": False})
            continue
        ok = actual <= thr if name in _MAX_CRITERIA else actual >= thr
        op = "<=" if name in _MAX_CRITERIA else ">="
        criteria.append({"criterion": name, "threshold": f"{op} {thr}", "actual": actual, "ok": ok})
    go = all(c["ok"] for c in criteria)
    failed = [c["criterion"] for c in criteria if not c["ok"]]
    result = {
        "profile": profile, "decision": "GO" if go else "NO-GO", "criteria": criteria, "missing_metrics": missing,
        "metrics": m,
        "rationale": ("tous les critères de sortie du profil sont atteints ; risque résiduel non nul "
                      "(principe 1 : les tests montrent la présence de défauts, pas leur absence)") if go else
                     f"critères non atteints : {', '.join(failed)}"
                     + (f" ; mesures manquantes : {', '.join(missing)} (lancer les outils correspondants)"
                        if missing else ""),
    }
    save_json("exit_criteria.json", result)
    return result


# ======================================================================== MCP


def register(mcp: FastMCP) -> None:
    @mcp.tool(name="mutation_score")
    def _mut(modules: list[str] | None = None, suite_path: str | None = None, target: str | None = None,
             max_mutants: int = 40, seed: int = 0) -> dict:
        """ÉVALUATION — Score de mutation : injecte de petits défauts (opérateurs < <=, + -, and or,
        constantes ±1, return supprimé) et mesure combien la suite en détecte. Renvoie la liste des mutants
        SURVIVANTS (fichier, ligne, opérateur, diff) : chacun révèle un test manquant.

        Utiliser QUAND tous les tests passent et qu'on veut savoir s'ils sont vraiment efficaces, et pour la
        boucle anti-pesticide (principe 5) : écrire des tests ciblés sur les survivants puis re-mesurer.
        NE PAS utiliser tant que la suite n'existe pas, ni pour trouver les lignes non exécutées (run_coverage).
        modules ⊂ {hours, bonus, tax, money, payslip} (défaut : tous) ; échantillon seedé de max_mutants.
        Exemple : {"modules": ["hours", "bonus"], "max_mutants": 30}
        """
        return mutation_run(modules, suite_path, target, max_mutants, seed)

    @mcp.tool(name="traceability_matrix")
    def _trace(suite_path: str | None = None) -> dict:
        """ÉVALUATION — Matrice de traçabilité bidirectionnelle exigence ↔ tests ↔ dernier résultat.

        Lit requirements.md, les marqueurs @pytest.mark.req des tests et artifacts/runs/latest.json.
        Renvoie les exigences NON COUVERTES, en échec, les tests orphelins (sans exigence) et le % de
        couverture des exigences (écrit aussi artifacts/traceability.md).
        Utiliser QUAND il faut savoir quelles exigences sont testées / non testées, ou avant exit_criteria_check.
        NE PAS utiliser pour exécuter des tests (lancer run_tests avant pour des statuts à jour).
        Exemple : {}
        """
        return traceability(suite_path)

    @mcp.tool(name="exit_criteria_check")
    def _exit(profile: str = "standard", metrics: dict[str, float] | None = None) -> dict:
        """ÉVALUATION DES CRITÈRES DE SORTIE — Décision GO / NO-GO motivée selon le profil de criticité.

        Seuils : low = couverture lignes ≥ 60 % ; standard = lignes ≥ 80 %, mutation ≥ 60 %, exigences
        couvertes ≥ 80 %, 0 test en échec, 0 défaut critique ouvert ; critical = lignes ≥ 90 %, mutation ≥ 80 %,
        100 % des exigences couvertes, 0 test en échec, 0 défaut critique ouvert (principe 6 : le contexte).
        Les métriques sont lues dans artifacts/ (run_coverage, mutation_score, traceability_matrix, run_tests).
        Utiliser QUAND on demande « peut-on livrer ? », en fin de cycle, après avoir produit les mesures.
        NE PAS utiliser avant d'avoir lancé les mesures (sinon NO-GO pour mesures manquantes).
        Exemple : {"profile": "critical"}
        """
        return exit_criteria(profile, metrics)
