"""Valide la vérité terrain : la suite dorée passe à 100 % sur reference/ et tue chacun des 12 bugs.

Usage : python sut/scripts/check_golden.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from bugs import BUGGY, REFERENCE, SUT, copy_tree, inject, load_bugs

GOLDEN = SUT / "golden" / "test_golden.py"


def run(target: Path) -> tuple[int, int, list[str]]:
    with tempfile.TemporaryDirectory() as td:
        report = Path(td) / "r.json"
        env = {**os.environ, "PYTHONPATH": str(target), "PYTHONDONTWRITEBYTECODE": "1"}
        subprocess.run(
            [sys.executable, "-m", "pytest", str(GOLDEN), "-q", "-p", "no:cacheprovider",
             "--json-report", f"--json-report-file={report}"],
            env=env, capture_output=True, text=True, cwd=SUT.parent,
        )
        data = json.loads(report.read_text(encoding="utf-8"))
    tests = data["tests"]
    failed = [t["nodeid"].split("::")[-1] for t in tests if t["outcome"] != "passed"]
    return len(tests), len(tests) - len(failed), failed


def main() -> int:
    total, passed, failed = run(REFERENCE)
    ok = passed == total
    print(f"reference : {passed}/{total} passés {'OK' if ok else 'ECHEC ' + str(failed)}")
    killed = 0
    for b in load_bugs():
        with tempfile.TemporaryDirectory() as td:
            tgt = Path(td) / "t"
            copy_tree(REFERENCE, tgt)
            inject(tgt, b)
            _, _, f = run(tgt)
        killed += bool(f)
        print(f"{b['id']:6s} {'TUÉ ' if f else 'SURVIT'} par {len(f)} test(s) : {', '.join(f[:3])}")
    total_b, passed_b, _ = run(BUGGY)
    print(f"v1_buggy : {passed_b}/{total_b} passés")
    print(f"Bugs tués : {killed}/12")
    return 0 if ok and killed == 12 else 1


if __name__ == "__main__":
    sys.exit(main())
