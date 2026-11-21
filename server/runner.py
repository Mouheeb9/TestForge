"""Exécution de pytest en sous-processus (timeout, rapport JSON) — partagée par les outils d'exécution."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from server import config
from server.models import RunResult, TestOutcome


def _env(target: Path, extra: dict[str, str] | None = None) -> dict[str, str]:
    paths = [str(target), str(config.PROJECT_ROOT)]
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(paths), "PYTHONDONTWRITEBYTECODE": "1",
           "PYTHONIOENCODING": "utf-8"}
    env.pop("COVERAGE_PROCESS_START", None)
    env.update(extra or {})
    return env


def pytest_cmd(paths: list[str], report: Path, extra: list[str] | None = None) -> list[str]:
    return [*paths, "-q", "-p", "no:cacheprovider", "-p", "server.pytest_plugin",
            "-W", "ignore::pytest.PytestUnknownMarkWarning", "--json-report", f"--json-report-file={report}",
            "--json-report-omit", "warnings", "streams", *(extra or [])]


def run_pytest(paths: list[str], target: Path, timeout: float = 120, extra_args: list[str] | None = None,
               prefix: list[str] | None = None, extra_env: dict[str, str] | None = None) -> dict[str, Any]:
    """Lance pytest ; renvoie le rapport JSON brut (+ ``_timeout`` / ``_stdout`` en cas de problème)."""
    with tempfile.TemporaryDirectory() as td:
        report = Path(td) / "report.json"
        cmd = [*(prefix or [sys.executable, "-m", "pytest"]), *pytest_cmd(paths, report, extra_args)]
        try:
            proc = subprocess.run(cmd, cwd=str(config.PROJECT_ROOT), env=_env(target, extra_env),
                                  stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  timeout=timeout)
        except subprocess.TimeoutExpired:
            return {"_timeout": True, "tests": [], "summary": {}}
        if not report.exists():
            return {"_error": True, "_stdout": (proc.stdout + proc.stderr)[-3000:], "tests": [], "summary": {}}
        data = json.loads(report.read_text(encoding="utf-8"))
        data["_returncode"] = proc.returncode
        return data


def _message(t: dict) -> str:
    for phase in ("setup", "call", "teardown"):
        ph = t.get(phase) or {}
        if ph.get("outcome") == "failed" or ph.get("crash"):
            crash = ph.get("crash") or {}
            msg = crash.get("message") or ph.get("longrepr") or ""
            return str(msg)[:600]
    return ""


def to_run_result(data: dict, suite: str, target: Path) -> RunResult:
    tests = []
    counts = {"passed": 0, "failed": 0, "error": 0, "skipped": 0}
    for t in data.get("tests", []):
        outcome = t.get("outcome", "error")
        if outcome not in counts:
            outcome = "failed" if outcome in ("xpassed",) else ("skipped" if outcome == "xfailed" else "error")
        counts[outcome] += 1
        tests.append(TestOutcome(
            nodeid=t["nodeid"], outcome=outcome,  # type: ignore[arg-type]
            duration=round(sum((t.get(p) or {}).get("duration", 0) for p in ("setup", "call", "teardown")), 4),
            req_ids=(t.get("metadata") or {}).get("req_ids", []), message=_message(t)))
    collect_errors = [c for c in data.get("collectors", []) if c.get("outcome") == "failed"]
    errors = counts["error"] + len(collect_errors)
    if data.get("_error") or data.get("_timeout"):
        errors = max(errors, 1)
    return RunResult(suite=suite, target=str(target), passed=counts["passed"], failed=counts["failed"],
                     errors=errors, skipped=counts["skipped"], duration=round(data.get("duration", 0.0), 3),
                     tests=tests)
