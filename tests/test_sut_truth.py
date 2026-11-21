"""La vérité terrain du SUT est cohérente (Phase 1 « Done when »)."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _run(script: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(ROOT / "sut" / "scripts" / script)], capture_output=True,
                          text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})


def test_buggy_matches_bugs_yaml():
    r = _run("build_buggy.py")
    assert r.returncode == 0, r.stdout + r.stderr


def test_golden_kills_all_bugs():
    r = _run("check_golden.py")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Bugs tués : 12/12" in r.stdout
