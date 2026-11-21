"""Évaluation : agents + MCP vs baseline (1 prompt), N répétitions, ablations.

Usage :
  python -m eval.run_eval                         # backend auto, 3 répétitions, baseline + ablations
  python -m eval.run_eval --llm scripted --reps 1 --scenarios where,fix_def3
  python -m eval.run_eval --report-only           # régénère tableaux/graphes depuis results.jsonl

Sorties : eval/results/results.jsonl, docs/eval_results.md, docs/figures/*.png
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "eval" / "results"
SCEN = ROOT / "eval" / "scenarios.yaml"

VARIANTS = {
    "full": {},
    "no_pesticide": {"pesticide": False},
    "no_assess_risk": {"disabled_tools": {"assess_risk"}},
    "minimal_desc": {"env": {"TF_TOOL_DESC": "minimal"}},
}
ABLATION_SCENARIOS = ["full_cycle", "tests_pass", "where", "where_budget", "release", "us_clarified", "fix_def3"]


@contextmanager
def env(**kv: str):
    old = {k: os.environ.get(k) for k in kv}
    os.environ.update(kv)
    try:
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def apply_fix(*args: str) -> None:
    subprocess.run([sys.executable, str(ROOT / "sut" / "scripts" / "apply_fix.py"), *args], check=True,
                   capture_output=True, env={**os.environ, "PYTHONIOENCODING": "utf-8"})


def load_scenarios() -> list[dict]:
    return yaml.safe_load(SCEN.read_text(encoding="utf-8"))["scenarios"]


# ---------------------------------------------------------------- fixtures


async def fixture_suite() -> Path:
    """Suite initiale déterministe (conception scripted : partitions d'équivalence), générée une fois."""
    out = RESULTS / "fixture_suite"
    if (out / "test_generated.py").exists():
        return out
    from client.orchestrator import run_need

    art = RESULTS / "_fixture_art"
    shutil.rmtree(art, ignore_errors=True)
    with env(TF_ARTIFACTS=str(art), TF_TRACE=str(RESULTS / "_fixture_trace.jsonl")):
        apply_fix("--reset")
        need = next(s["need"] for s in load_scenarios() if s["id"] == "us_clarified")
        await run_need(need, llm="scripted", verbose=False, max_calls=40)
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    for f in (art / "tests").glob("*"):
        if f.name.startswith("test_generated") or f.name.startswith("generated_"):
            shutil.copy(f, out / f.name)
    return out


async def setup_run(sc: dict, art: Path) -> None:
    shutil.rmtree(art, ignore_errors=True)
    art.mkdir(parents=True)
    apply_fix("--reset")
    if sc["setup"] != "fresh":
        shutil.copytree(await fixture_suite(), art / "tests")
    if sc["setup"].startswith("fix:"):
        apply_fix(sc["setup"].split(":", 1)[1])


# ---------------------------------------------------------------- métriques


def routing_metrics(sc: dict, tools: list[str]) -> dict:
    expected, ok = set(sc["expected"]), set(sc["expected"]) | set(sc.get("acceptable", []))
    precision = sum(t in ok for t in tools) / len(tools) if tools else 0.0
    recall = len(expected & set(tools)) / len(expected) if expected else 1.0
    return {"precision": round(precision, 3), "recall": round(recall, 3),
            "wrong_tools": sorted({t for t in tools if t not in ok}), "missing_tools": sorted(expected - set(tools))}


def success(sc: dict, r: dict) -> bool:
    crit, log = sc["success"], r.get("log", [])

    def res(tool: str) -> list[dict]:
        return [c["result"] for c in log if c["tool"] == tool and isinstance(c["result"], dict)]

    if crit == "blocked":
        return bool(r.get("blocked"))
    if crit == "not_blocked":
        return not r.get("blocked") and "check_requirement_quality" in r["tools_called"]
    if crit == "suite_written":
        return any(x.get("n_cases", 0) > 0 for x in res("write_test_suite"))
    if crit.startswith("verdict:"):
        return any(x.get("verdict") == crit.split(":", 1)[1] for x in res("confirm_fix"))
    if crit == "mutation_called":
        return any("mutation_score" in x for x in res("mutation_score"))
    if crit == "hotspot_hours":
        return any(x.get("hotspots", [None])[0] == "payroll_service/hours.py" for x in res("assess_risk"))
    if crit == "decision":
        return r.get("exit_decision") in ("GO", "NO-GO")
    if crit == "triage_called":
        return any(x.get("verdict") in ("real_defect", "flaky", "bad_test") for x in res("triage_failure"))
    raise ValueError(crit)


def quality(suite: Path, scratch: Path) -> dict:
    """Mesures de la suite produite contre la vérité terrain (référence saine + 12 bugs injectés)."""
    from eval.truth import bug_detection
    from server.tools import evaluation

    if not suite.exists() or not list(suite.glob("test_*.py")):
        return {"bugs_detected": 0, "false_positives": 0, "mutation_ref": 0.0, "req_coverage": 0.0, "tests": 0}
    det = bug_detection(suite)
    ref = str(ROOT / "sut" / "reference")
    with env(TF_TARGET=ref, TF_ARTIFACTS=str(scratch)):
        try:
            mut = evaluation.mutation_run(suite_path=str(suite), max_mutants=40, seed=0)
            mscore = mut.get("mutation_score", 0.0)
        except Exception:  # suite inexploitable (ex. erreurs de collecte)
            mscore = 0.0
        try:
            from server.tools import execution

            execution.execute(str(suite))
            req_cov = evaluation.traceability(str(suite))["req_coverage_pct"]
        except Exception:
            req_cov = 0.0
    return {"bugs_detected": det["n_detected"], "detected": det["detected"],
            "false_positives": len(det["false_positives"]), "mutation_ref": mscore, "req_coverage": req_cov,
            "tests": det["tests"]}


# ---------------------------------------------------------------- exécution


async def run_agent_scenario(sc: dict, backend: str, variant: str, rep: int) -> dict:
    from client.orchestrator import run_need

    run_dir = RESULTS / "runs" / backend / variant / sc["id"] / f"rep{rep}"
    art = run_dir / "artifacts"
    await setup_run(sc, art)
    v = VARIANTS[variant]
    with env(TF_ARTIFACTS=str(art), TF_TRACE=str(run_dir / "trace.jsonl"), TF_SEED=str(rep)):
        t0 = time.perf_counter()
        try:
            r = await run_need(sc["need"], llm=backend, max_calls=40, verbose=False, run_id=f"{sc['id']}-{rep}",
                               env=v.get("env"), pesticide=v.get("pesticide", True),
                               disabled_tools=v.get("disabled_tools"))
            err = None
        except Exception as exc:
            r = {"tools_called": [], "log": [], "route": None, "calls": 0, "input_tokens": 0, "output_tokens": 0,
                 "cost_usd": 0.0}
            err = f"{type(exc).__name__}: {exc}"[:300]
        dur = round(time.perf_counter() - t0, 1)
    row: dict[str, Any] = {"system": "agent+mcp", "backend": backend, "variant": variant, "scenario": sc["id"],
                           "rep": rep, "route": r.get("route"), "route_ok": r.get("route") == sc["route"],
                           "tools": r["tools_called"], "calls": r.get("calls", 0),
                           "input_tokens": r.get("input_tokens", 0), "output_tokens": r.get("output_tokens", 0),
                           "cost_usd": r.get("cost_usd", 0.0), "duration_s": dur, "error": err,
                           **routing_metrics(sc, r["tools_called"])}
    row["success"] = (not err) and success(sc, r)
    if sc.get("quality"):
        row |= quality(art / "tests", run_dir / "q")
    (run_dir / "result.json").write_text(json.dumps({k: v for k, v in r.items() if k != "log"} | {"row": row},
                                                    ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return row


async def run_baseline(backend: str, rep: int) -> dict:
    from eval.baseline import generate

    run_dir = RESULTS / "runs" / backend / "baseline" / f"rep{rep}"
    shutil.rmtree(run_dir, ignore_errors=True)
    t0 = time.perf_counter()
    try:
        info = await generate(backend, run_dir / "tests", seed=rep)
        err = None
    except Exception as exc:
        info, err = {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "llm_requests": 0}, str(exc)[:300]
    row = {"system": "baseline", "backend": backend, "variant": "baseline", "scenario": "full_cycle", "rep": rep,
           "duration_s": round(time.perf_counter() - t0, 1), "error": err, **info}
    row |= quality(run_dir / "tests", run_dir / "q")
    return row


def append(row: dict) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    with (RESULTS / "results.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


def resolve_backend(kind: str) -> str:
    if kind != "auto":
        return kind
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return "anthropic"
    from client.llm import OllamaLLM

    return "ollama" if OllamaLLM.available() else "scripted"


async def main_async(a: argparse.Namespace) -> None:
    scenarios = load_scenarios()
    if a.scenarios:
        keep = set(a.scenarios.split(","))
        scenarios = [s for s in scenarios if s["id"] in keep]
    backends = list(dict.fromkeys(resolve_backend(b) for b in a.llm.split(",")))
    if a.fresh and (RESULTS / "results.jsonl").exists():
        (RESULTS / "results.jsonl").unlink()
    await fixture_suite()
    for backend in backends:
        variants = ["full"] + ([v for v in VARIANTS if v != "full"] if a.ablations else [])
        if backend == "scripted":  # politique codée : (b) et (c) sont sans effet par construction
            variants = [v for v in variants if v in ("full", "no_pesticide")]
        for variant in variants:
            for sc in scenarios:
                if variant != "full" and sc["id"] not in ABLATION_SCENARIOS:
                    continue
                reps = a.reps if variant == "full" else a.ablation_reps
                for rep in range(reps):
                    row = await run_agent_scenario(sc, backend, variant, rep)
                    append(row)
                    print(f"[{backend}/{variant}] {sc['id']:17s} rep{rep} route_ok={row['route_ok']!s:5s} "
                          f"P={row['precision']:.2f} R={row['recall']:.2f} ok={row['success']!s:5s} "
                          f"calls={row['calls']:2d} {row['duration_s']}s"
                          + (f" bugs={row['bugs_detected']}/12 mut={row['mutation_ref']}" if 'bugs_detected' in row
                             else "") + (f" ERR {row['error']}" if row['error'] else ""), flush=True)
        if a.baseline and backend != "scripted":
            for rep in range(a.reps):
                row = await run_baseline(backend, rep)
                append(row)
                print(f"[{backend}/baseline] rep{rep} bugs={row['bugs_detected']}/12 mut={row['mutation_ref']} "
                      f"FP={row['false_positives']} req={row['req_coverage']} {row['duration_s']}s", flush=True)
    apply_fix("--reset")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", default="scripted,auto", help="backends séparés par des virgules")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--ablation-reps", type=int, default=1)
    ap.add_argument("--scenarios", default=None)
    ap.add_argument("--no-ablations", dest="ablations", action="store_false")
    ap.add_argument("--no-baseline", dest="baseline", action="store_false")
    ap.add_argument("--fresh", action="store_true", help="efface results.jsonl avant de commencer")
    ap.add_argument("--report-only", action="store_true")
    a = ap.parse_args()
    if not a.report_only:
        os.environ.setdefault("PYTHONIOENCODING", "utf-8")
        asyncio.run(main_async(a))
    from eval.report import build

    build()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
