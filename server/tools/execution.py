"""Activité « Exécution des tests » : exécution, couverture, régression, confirmation, triage des échecs."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import yaml
from mcp.server.fastmcp import FastMCP

from server import config
from server.models import Defect, RunResult, load_json, load_requirements, save_json
from server.runner import run_pytest, to_run_result
from server.tools.implementation import _safe_name

PKG = "payroll_service"

# ------------------------------------------------------------------ résolution


def resolve_suite(suite_path: str | None) -> Path:
    default = config.artifacts_dir() / "tests"
    p = config.resolve(suite_path, default)
    sut = config.sut_dir().resolve()
    if p.resolve().is_relative_to(sut):
        raise ValueError("les suites dans sut/ ne sont pas accessibles aux agents (seulement artifacts/tests)")
    if not p.exists():
        raise ValueError(f"suite introuvable : {p} (écrire d'abord des tests avec write_test_suite)")
    return p


def resolve_target(target: str | None) -> Path:
    if target in (None, "", "default"):
        return config.target_dir()
    if target in ("work", "v1_buggy"):
        return config.sut_dir() / target
    raise ValueError("target ∈ {default, work, v1_buggy} (la référence saine n'est pas accessible)")


def _suite_root(suite: Path) -> Path:
    return suite if suite.is_dir() else suite.parent


def _rootdir_args(suite: Path) -> list[str]:
    return [f"--rootdir={_suite_root(suite)}"]


def _summary(r: RunResult, limit: int = 25) -> dict[str, Any]:
    failing = [t for t in r.tests if t.outcome in ("failed", "error")]
    return {
        "passed": r.passed, "failed": r.failed, "errors": r.errors, "skipped": r.skipped, "total": r.total,
        "duration_s": r.duration, "target": r.target,
        "failures": [{"nodeid": t.nodeid, "req_ids": t.req_ids, "message": t.message[:240]} for t in failing[:limit]],
        "failures_truncated": max(0, len(failing) - limit),
        "req_ids_exercised": sorted({q for t in r.tests for q in t.req_ids}),
    }


def execute(suite_path: str | None = None, target: str | None = None, select: list[str] | None = None,
            keyword: str | None = None, timeout: float = 180, save: bool = True) -> RunResult:
    suite = resolve_suite(suite_path)
    tgt = resolve_target(target)
    paths = [str(_suite_root(suite) / s) for s in select] if select else [str(suite)]
    extra = _rootdir_args(suite) + (["-k", keyword] if keyword else [])
    data = run_pytest(paths, tgt, timeout=timeout, extra_args=extra)
    result = to_run_result(data, str(suite), tgt)
    if data.get("_error"):
        result.tests.append(_error_outcome(data.get("_stdout", "")))
    if save:
        save_json("runs/latest.json", result)
        save_json(f"runs/run-{time.strftime('%Y%m%d-%H%M%S')}.json", result)
    return result


def _error_outcome(text: str):
    from server.models import TestOutcome
    return TestOutcome(nodeid="<collection>", outcome="error", message=text[-600:])


# ------------------------------------------------------------------ couverture


def coverage_run(suite_path: str | None = None, target: str | None = None, timeout: float = 240) -> dict:
    suite = resolve_suite(suite_path)
    tgt = resolve_target(target)
    pkg_dir = tgt / PKG
    with tempfile.TemporaryDirectory() as td:
        data_file = Path(td) / ".coverage"
        prefix = [sys.executable, "-m", "coverage", "run", "--branch", f"--source={pkg_dir}",
                  f"--data-file={data_file}", "-m", "pytest"]
        data = run_pytest([str(suite)], tgt, timeout=timeout, extra_args=_rootdir_args(suite), prefix=prefix)
        out_json = Path(td) / "cov.json"
        subprocess.run([sys.executable, "-m", "coverage", "json", f"--data-file={data_file}", "-o", str(out_json),
                        "-q"], stdin=subprocess.DEVNULL, capture_output=True, text=True, cwd=str(config.PROJECT_ROOT))
        if not out_json.exists():
            raise RuntimeError("couverture indisponible (aucune donnée collectée)")
        cov = json.loads(out_json.read_text(encoding="utf-8"))
    files = {}
    for fname, f in cov["files"].items():
        s = f["summary"]
        rel = Path(fname).resolve()
        key = rel.relative_to(tgt.resolve()).as_posix() if rel.is_relative_to(tgt.resolve()) else fname
        files[key] = {
            "line_pct": round(100 * s["covered_lines"] / s["num_statements"], 1) if s["num_statements"] else 100.0,
            "branch_pct": round(100 * s["covered_branches"] / s["num_branches"], 1) if s.get("num_branches") else 100.0,
            "missing_lines": f.get("missing_lines", []),
            "missing_branches": f.get("missing_branches", [])[:20],
        }
    t = cov["totals"]
    result = {
        "line_pct": round(100 * t["covered_lines"] / t["num_statements"], 1) if t["num_statements"] else 0.0,
        "branch_pct": round(100 * t["covered_branches"] / t["num_branches"], 1) if t.get("num_branches") else 0.0,
        "files": files, "tests_run": len(data.get("tests", [])), "target": str(tgt),
    }
    save_json("coverage/latest.json", result)
    return result


# ------------------------------------------------------------------ régression


def _module_imports(tree: ast.AST) -> set[str]:
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] == PKG:
            if node.module == PKG:
                mods.update(f"{PKG}.{a.name}" for a in node.names)
            else:
                mods.add(node.module)
        elif isinstance(node, ast.Import):
            mods.update(a.name for a in node.names if a.name.split(".")[0] == PKG)
    return mods


def import_graph(tgt: Path) -> dict[str, set[str]]:
    graph = {}
    for f in sorted((tgt / PKG).glob("*.py")):
        mod = f"{PKG}.{f.stem}" if f.stem != "__init__" else PKG
        graph[mod] = _module_imports(ast.parse(f.read_text(encoding="utf-8")))
    return graph


def closure(mods: set[str], graph: dict[str, set[str]]) -> set[str]:
    seen, stack = set(), list(mods)
    while stack:
        m = stack.pop()
        if m in seen:
            continue
        seen.add(m)
        stack.extend(graph.get(m, ()))
    return seen


def test_dependencies(suite: Path, graph: dict[str, set[str]]) -> dict[str, set[str]]:
    """nodeid (relatif à la suite) -> modules du SUT dont dépend le test (fermeture transitive)."""
    deps: dict[str, set[str]] = {}
    files = [suite] if suite.is_file() else sorted(suite.glob("test_*.py"))
    root = _suite_root(suite)
    for f in files:
        tree = ast.parse(f.read_text(encoding="utf-8"))
        top = set()
        for node in tree.body:
            if isinstance(node, ast.Import | ast.ImportFrom):
                top |= _module_imports(node)
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test"):
                deps[f"{f.relative_to(root).as_posix()}::{node.name}"] = closure(top | _module_imports(node), graph)
    return deps


def regression(base_ref: str = "HEAD~1", head_ref: str = "HEAD", suite_path: str | None = None,
               target: str | None = None) -> dict:
    tgt = resolve_target(target)
    suite = resolve_suite(suite_path)
    proc = subprocess.run(["git", "-C", str(tgt), "diff", "--name-only", f"{base_ref}..{head_ref}"],
                          stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if proc.returncode != 0:
        raise ValueError(f"git diff impossible : {proc.stderr.strip()}")
    changed_files = [f for f in proc.stdout.split() if f.endswith(".py")]
    changed = {f"{PKG}.{Path(f).stem}" for f in changed_files if f.startswith(PKG + "/")}
    graph = import_graph(tgt)
    deps = test_dependencies(suite, graph)
    selected = sorted(n for n, d in deps.items() if d & changed)
    out: dict[str, Any] = {"base_ref": base_ref, "head_ref": head_ref, "changed_files": changed_files,
                           "changed_modules": sorted(changed), "tests_total": len(deps),
                           "tests_selected": len(selected), "selected": selected[:50]}
    if not selected:
        out["verdict"] = "aucun test impacté"
        return out
    r = execute(str(suite), target, select=selected)
    out["result"] = _summary(r)
    failing = {t.nodeid for t in r.tests if t.outcome in ("failed", "error")}
    if not failing:
        out["verdict"] = "aucune régression sur les tests impactés"
        return out
    # Distinguer régression (vert sur base_ref, rouge sur head_ref) et échec préexistant (rouge des deux côtés)
    base_outcomes = _outcomes_at_ref(tgt, base_ref, suite, selected)
    if base_outcomes is None:
        out["verdict"] = "échecs sur les tests impactés (comparaison avec base_ref impossible)"
        return out
    regressions = sorted(n for n in failing if base_outcomes.get(n) == "passed")
    out["regressions"] = regressions
    out["pre_existing_failures"] = sorted(failing - set(regressions))
    out["fixed_since_base"] = sorted(n for n, o in base_outcomes.items() if o != "passed" and n not in failing)
    out["verdict"] = ("régression détectée" if regressions else
                      "aucune régression (échecs préexistants déjà rouges sur base_ref)")
    return out


def _outcomes_at_ref(repo: Path, ref: str, suite: Path, selected: list[str]) -> dict[str, str] | None:
    import io
    import zipfile

    proc = subprocess.run(["git", "-C", str(repo), "archive", "--format=zip", ref], stdin=subprocess.DEVNULL, capture_output=True)
    if proc.returncode != 0:
        return None
    with tempfile.TemporaryDirectory() as td:
        zipfile.ZipFile(io.BytesIO(proc.stdout)).extractall(td)
        paths = [str(_suite_root(suite) / s) for s in selected]
        data = run_pytest(paths, Path(td), extra_args=_rootdir_args(suite))
    return {t["nodeid"]: t["outcome"] for t in data.get("tests", [])}


# ------------------------------------------------------------------ défauts


def load_defects() -> list[Defect]:
    return [Defect(**d) for d in load_json("defects.json", default=[])]


def save_defects(defects: list[Defect]) -> None:
    save_json("defects.json", defects)


def tracker_reports() -> dict[str, dict]:
    p = config.sut_dir() / "defect_reports.yaml"
    if not p.exists():
        return {}
    return {r["id"]: r for r in yaml.safe_load(p.read_text(encoding="utf-8"))["reports"]}


def find_defect(defect_id: str) -> Defect | None:
    for d in load_defects():
        if d.id == defect_id:
            return d
    rep = tracker_reports().get(defect_id)
    if rep:
        return Defect(id=rep["id"], title=rep["title"], req_id=rep.get("req_id"),
                      failure_observed=rep["title"], severity=rep.get("severity", "major"))
    return None


def upsert_defect(defect: Defect) -> None:
    ds = [d for d in load_defects() if d.id != defect.id] + [defect]
    save_defects(ds)


def confirm(defect_id: str, suite_path: str | None = None, target: str | None = None) -> dict:
    d = find_defect(defect_id)
    if d is None:
        known = [x.id for x in load_defects()] + list(tracker_reports())
        return {"defect_id": defect_id, "verdict": "unknown_defect", "known_defects": known}
    r = execute(suite_path, target)
    primary = [t for t in r.tests if d.test_nodeid and t.nodeid == d.test_nodeid]
    if not primary:  # pas de test d'origine (ou il a été retiré de la suite) : tests de l'exigence
        primary = [t for t in r.tests if d.req_id and d.req_id in t.req_ids]
    pids = {t.nodeid for t in primary}
    neighbors = [t for t in r.tests if t.nodeid not in pids and d.req_id and d.req_id in t.req_ids]
    others_failed = [t.nodeid for t in r.tests if t.nodeid not in pids and t not in neighbors
                     and t.outcome in ("failed", "error")]
    if not primary:
        return {"defect_id": d.id, "req_id": d.req_id, "verdict": "no_test",
                "advice": f"aucun test ne couvre {d.req_id} : concevoir des tests (extract_test_conditions, "
                          "generate_boundary_values…) puis relancer confirm_fix"}
    p_fail = [t.nodeid for t in primary if t.outcome in ("failed", "error")]
    n_fail = [t.nodeid for t in neighbors if t.outcome in ("failed", "error")]
    verdict = "not_fixed" if p_fail else "confirmed_fixed"
    d.status = "confirmed" if verdict == "confirmed_fixed" else "open"
    upsert_defect(d)
    return {"defect_id": d.id, "req_id": d.req_id, "title": d.title, "verdict": verdict,
            "primary_tests": len(primary), "primary_failed": p_fail,
            "neighbor_tests": len(neighbors), "neighbor_failed": n_fail,
            "other_failures": len(others_failed),
            "next": "lancer run_regression pour vérifier l'absence de régression"
            if verdict == "confirmed_fixed" else "le correctif ne fait pas passer les tests du défaut"}


# ------------------------------------------------------------------ triage

_BAD_TEST_MARKERS = ("ImportError", "ModuleNotFoundError", "NameError", "SyntaxError", "AttributeError",
                     "unexpected keyword argument", "missing 1 required", "required positional argument",
                     "fixture", "takes ", "IndentationError")


def _find_case(nodeid: str, suite: Path) -> dict | None:
    func = nodeid.split("::")[-1].split("[")[0]
    for f in sorted(_suite_root(suite).glob("*_cases.json")):
        for c in json.loads(f.read_text(encoding="utf-8")):
            if func == f"test_{_safe_name(c['id'])}":
                return c
    return None


def triage(nodeid: str, suite_path: str | None = None, target: str | None = None, reruns: int = 3) -> dict:
    suite = resolve_suite(suite_path)
    outcomes, messages = [], []
    for _ in range(max(1, reruns)):
        r = execute(str(suite), target, select=[nodeid], save=False)
        if not r.tests:
            return {"nodeid": nodeid, "verdict": "bad_test", "confidence": 0.9,
                    "justification": "le test n'a pas pu être collecté/exécuté (nodeid introuvable ou erreur "
                                     "de collecte)"}
        t = r.tests[0]
        outcomes.append(t.outcome)
        messages.append(t.message)
    n_fail = sum(o in ("failed", "error") for o in outcomes)
    msg = next((m for m in messages if m), "")
    base = {"nodeid": nodeid, "runs": outcomes, "message": msg[:400]}
    if 0 < n_fail < len(outcomes):
        return base | {"verdict": "flaky", "confidence": 0.9,
                       "justification": f"résultat instable : {n_fail}/{len(outcomes)} échecs sur des réexécutions "
                                        "identiques (faux positif probable)"}
    if n_fail == 0:
        return base | {"verdict": "flaky", "confidence": 0.6,
                       "justification": "l'échec n'est pas reproductible : passe sur toutes les réexécutions"}
    if any(k in msg for k in _BAD_TEST_MARKERS):
        return base | {"verdict": "bad_test", "confidence": 0.85,
                       "justification": "l'erreur vient du code du test (import, nom, signature), pas du SUT"}
    case = _find_case(nodeid, suite)
    req_ids = (case or {}).get("req_ids") or r.tests[0].req_ids
    known = {q.id for q in load_requirements()}
    if not req_ids:
        return base | {"verdict": "bad_test", "confidence": 0.5,
                       "justification": "test orphelin : son oracle n'est rattaché à aucune exigence, l'attendu "
                                        "ne peut pas être justifié"}
    unknown = [q for q in req_ids if q not in known]
    if unknown:
        return base | {"verdict": "bad_test", "confidence": 0.7,
                       "justification": f"le test référence des exigences inexistantes : {unknown}"}
    # Défaillance reproductible, oracle traçable : vrai défaut probable -> enregistrement dans defects.json
    existing = load_defects()
    for d in existing:
        if d.test_nodeid == nodeid and d.status == "open":
            defect = d
            break
    else:
        defect = Defect(id=f"TF-{len(existing) + 1:03d}", title=f"Échec reproductible de {nodeid.split('::')[-1]}",
                        req_id=req_ids[0], failure_observed=msg[:300], test_nodeid=nodeid,
                        severity=_severity(req_ids[0]))
        upsert_defect(defect)
    return base | {"verdict": "real_defect", "confidence": 0.8, "defect_id": defect.id, "req_ids": req_ids,
                   "justification": f"échec reproductible ({n_fail}/{len(outcomes)}), oracle traçable vers "
                                    f"{', '.join(req_ids)} ; lancer root_cause_5whys"}


def _severity(req_id: str) -> str:
    for q in load_requirements():
        if q.id == req_id:
            return {"critical": "critical", "standard": "major", "low": "minor"}[q.criticality]
    return "major"


# ------------------------------------------------------------------ MCP


def register(mcp: FastMCP) -> None:
    @mcp.tool(name="run_tests")
    def _run(suite_path: str | None = None, target: str | None = None, keyword: str | None = None) -> dict:
        """EXÉCUTION — Lance une suite pytest sur le SUT et renvoie des résultats structurés.

        Utiliser QUAND des tests existent (write_test_suite) et qu'il faut savoir lesquels passent/échouent.
        Renvoie compteurs, échecs (nodeid, exigences, message) et exigences exercées ; détail complet dans
        artifacts/runs/latest.json.
        NE PAS utiliser pour mesurer la couverture (run_coverage), ni pour un seul échec à diagnostiquer
        (triage_failure), ni après un correctif ciblé (confirm_fix / run_regression).
        suite_path défaut = artifacts/tests ; target ∈ {default, work, v1_buggy} ; keyword = filtre pytest -k.
        Exemple : {} ou {"keyword": "REQ_004 or hours"}
        """
        return _summary(execute(suite_path, target, keyword=keyword))

    @mcp.tool(name="run_coverage")
    def _cov(suite_path: str | None = None, target: str | None = None) -> dict:
        """EXÉCUTION / ÉVALUATION — Couverture de code (lignes + branches) du SUT par la suite, par fichier.

        Utiliser QUAND il faut savoir quelles parties du code ne sont jamais exécutées par les tests
        (lignes et branches manquantes) ou pour alimenter exit_criteria_check.
        NE PAS utiliser pour juger la qualité des assertions (une couverture de 100 % peut cacher des tests
        faibles : utiliser mutation_score).
        Exemple : {}
        """
        return coverage_run(suite_path, target)

    @mcp.tool(name="run_regression")
    def _reg(base_ref: str = "HEAD~1", head_ref: str = "HEAD", suite_path: str | None = None,
             target: str | None = None) -> dict:
        """EXÉCUTION (test de régression) — Sélectionne via `git diff base..head` les seuls tests impactés par
        les fichiers modifiés (graphe d'imports) et les exécute.

        Utiliser QUAND le code a changé (correctif, évolution) pour vérifier que rien d'autre n'est cassé,
        typiquement après confirm_fix.
        NE PAS utiliser pour confirmer qu'un défaut précis est corrigé (confirm_fix) ni comme première
        exécution d'une nouvelle suite (run_tests).
        Exemple : {"base_ref": "HEAD~1", "head_ref": "HEAD"}
        """
        return regression(base_ref, head_ref, suite_path, target)

    @mcp.tool(name="confirm_fix")
    def _confirm(defect_id: str, suite_path: str | None = None, target: str | None = None) -> dict:
        """EXÉCUTION (test de confirmation) — Rejoue les tests liés à un défaut (le test en échec ou ceux de son
        exigence) + ses voisins ; verdict confirmed_fixed / not_fixed / no_test.

        Utiliser QUAND quelqu'un annonce « j'ai corrigé DEF-n / TF-00n ». Le défaut est cherché dans
        artifacts/defects.json puis dans le bug tracker.
        NE PAS utiliser pour chercher de nouveaux défauts (run_tests) ; enchaîner ensuite run_regression.
        Exemple : {"defect_id": "DEF-3"}
        """
        return confirm(defect_id, suite_path, target)

    @mcp.tool(name="triage_failure")
    def _triage(nodeid: str, suite_path: str | None = None, target: str | None = None, reruns: int = 3) -> dict:
        """EXÉCUTION — Classe UN test rouge : real_defect / flaky / bad_test (faux positif), avec justification.

        Rejoue le test `reruns` fois (instabilité ?), examine l'erreur (vient-elle du test lui-même ?) et
        vérifie que l'oracle est traçable vers une exigence. Un real_defect est enregistré (id TF-xxx) dans
        artifacts/defects.json.
        Utiliser QUAND run_tests renvoie un échec, AVANT de le déclarer comme défaut.
        NE PAS utiliser sur un test vert ni pour corriger le code (tester ≠ déboguer).
        Exemple : {"nodeid": "test_generated.py::test_TC_7"}
        """
        return triage(nodeid, suite_path, target, reruns)
