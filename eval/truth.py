"""Évaluation contre la vérité terrain (bugs.yaml) — réservé à l'évaluation, jamais exposé aux agents.

Une suite « détecte » un bug si au moins un de ses tests passe sur la référence saine et échoue sur la
référence dans laquelle on n'a injecté QUE ce bug.
"""

from __future__ import annotations

import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from server import config
from server.runner import run_pytest

sys.path.insert(0, str(config.sut_dir() / "scripts"))
from bugs import REFERENCE, copy_tree, inject, load_bugs  # noqa: E402


def _outcomes(suite: Path, target: Path) -> dict[str, str]:
    root = suite if suite.is_dir() else suite.parent
    data = run_pytest([str(suite)], target, timeout=300, extra_args=[f"--rootdir={root}"])
    return {t["nodeid"]: t["outcome"] for t in data.get("tests", [])}


def bug_detection(suite: Path, workers: int = 4) -> dict:
    bugs = load_bugs()
    with tempfile.TemporaryDirectory() as td:
        targets = {"reference": REFERENCE}
        for b in bugs:
            t = Path(td) / b["id"]
            copy_tree(REFERENCE, t)
            inject(t, b)
            targets[b["id"]] = t
        with ThreadPoolExecutor(max_workers=workers) as ex:
            res = dict(zip(targets, ex.map(lambda t: _outcomes(suite, t), targets.values()), strict=True))
    ref = res.pop("reference")
    false_pos = sorted(n for n, o in ref.items() if o != "passed")
    green = {n for n, o in ref.items() if o == "passed"}
    per_bug = {}
    for b in bugs:
        killers = sorted(n for n, o in res[b["id"]].items() if n in green and o != "passed")
        per_bug[b["id"]] = killers
    detected = [k for k, v in per_bug.items() if v]
    return {"tests": len(ref), "false_positives": false_pos, "detected": detected, "n_detected": len(detected),
            "n_bugs": len(bugs), "per_bug": {k: v[:5] for k, v in per_bug.items()}}
