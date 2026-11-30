"""Les scénarios de démonstration (§11 du projet), enchaînés dans artifacts/demo/.

Usage : python -m client.demo [--llm scripted|anthropic|ollama] [--keep-fix]
"""

from __future__ import annotations

import argparse
import asyncio
import os
import shutil
import subprocess
import sys
from pathlib import Path

from client.orchestrator import run_need

ROOT = Path(__file__).resolve().parent.parent
CLARIFIED = ("« En tant qu'employé, je veux que mon net hebdomadaire soit égal au brut total moins 9.18 % de "
             "cotisations moins l'impôt afin d'être payé selon la loi. Critères d'acceptation : étant donné 40 h à "
             "20.00, quand le bulletin est calculé, alors le net vaut 692.58. »")
SCENARIOS = [
    ("1a", "Voici la user story du calcul de salaire, teste-la."),
    ("1b", f"Voici la user story clarifiée par le Product Owner : {CLARIFIED}"),
    ("2", "Mes tests passent à 100 %, je livre ?"),
    ("3", "J'ai corrigé DEF-3, que dois-je refaire ?"),
    ("4", "Version 1.1 : l'équipe a livré tous ses correctifs. On livre vendredi, suis-je prêt ?"),
]


def banner(s: str) -> None:
    print("\n" + "=" * 78 + f"\n{s}\n" + "=" * 78, flush=True)


def apply_fix(*args: str) -> None:
    subprocess.run([sys.executable, str(ROOT / "sut" / "scripts" / "apply_fix.py"), *args], check=True,
                   env={**os.environ, "PYTHONIOENCODING": "utf-8"})


async def main_async(llm: str | None, keep_fix: bool, max_calls: int) -> int:
    art = ROOT / "artifacts" / "demo"
    if art.exists():
        shutil.rmtree(art)
    os.environ["TF_ARTIFACTS"] = str(art)
    os.environ["TF_TRACE"] = str(ROOT / "logs" / "demo_trace.jsonl")
    apply_fix("--reset")
    results = []
    for sid, need in SCENARIOS:
        if sid == "3":
            banner("Simulation du correctif par le développeur : apply_fix.py DEF-3")
            apply_fix("DEF-3")
        if sid == "4":
            banner("Simulation : le développeur corrige tous les défauts restants (version candidate 1.1)")
            apply_fix("ALL")
        banner(f"Scénario {sid} : {need[:110]}")
        r = await run_need(need, llm=llm, max_calls=max_calls, run_id=f"demo-{sid}")
        results.append((sid, r))
        print("\n" + (r.get("summary") or "")[:1500])
        if r.get("questions_for_product_owner"):
            print("Questions au Product Owner :")
            for q in r["questions_for_product_owner"]:
                print(f"  - {q}")
        if r.get("mutation_history"):
            print(f"Score de mutation au fil des boucles : {' → '.join(f'{x} %' for x in r['mutation_history'])}")
        print(f"[{r['calls']} appels d'outils, {r['duration_s']} s, LLM {r['llm']}]")
    if not keep_fix:
        apply_fix("--reset")
    banner("Bilan")
    for sid, r in results:
        print(f"Scénario {sid:3s} route={r['route']:17s} appels={r['calls']:2d} décision={r.get('exit_decision')}  "
              f"rapport={'oui' if r.get('report_path') else 'non'}")
    print(f"\nRapport final : {art / 'test_summary_report.md'}")
    return 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", default=None)
    ap.add_argument("--keep-fix", action="store_true")
    ap.add_argument("--max-calls", type=int, default=40)
    a = ap.parse_args()
    return asyncio.run(main_async(a.llm, a.keep_fix, a.max_calls))


if __name__ == "__main__":
    raise SystemExit(main())
