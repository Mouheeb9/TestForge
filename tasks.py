"""Équivalent portable du Makefile (make n'existe pas toujours sous Windows).

Usage : uv run python tasks.py <commande>
  test | lint | demo | eval | eval-quick | eval-report | serve | tools | reset | truth
"""

from __future__ import annotations

import os
import subprocess
import sys

PY = sys.executable
ENV = {**os.environ, "PYTHONIOENCODING": "utf-8"}

COMMANDS: dict[str, list[list[str]]] = {
    "test": [[PY, "-m", "pytest"]],
    "lint": [[PY, "-m", "ruff", "check", "."]],
    "demo": [[PY, "-m", "client.demo"]],
    "eval": [[PY, "-m", "eval.run_eval", "--llm", "scripted,auto", "--reps", "3", "--fresh"]],
    "eval-quick": [[PY, "-m", "eval.run_eval", "--llm", "scripted", "--reps", "1", "--no-ablations", "--fresh"]],
    "eval-report": [[PY, "-m", "eval.run_eval", "--report-only"]],
    "serve": [[PY, "-m", "server.main"]],
    "tools": [[PY, "-m", "client.cli", "--list-tools"]],
    "reset": [[PY, "sut/scripts/apply_fix.py", "--reset"]],
    "truth": [[PY, "sut/scripts/build_buggy.py"], [PY, "sut/scripts/check_golden.py"]],
}


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print(__doc__)
        return 2
    for cmd in COMMANDS[sys.argv[1]]:
        r = subprocess.run(cmd + sys.argv[2:], env=ENV)
        if r.returncode:
            return r.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
