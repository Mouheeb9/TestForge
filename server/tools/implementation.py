"""Activité « Implémentation des tests » : transforme des cas de test structurés en fichier pytest.

Les fichiers sont écrits UNIQUEMENT dans ``artifacts/tests/`` (jamais dans ``sut/``).
"""

from __future__ import annotations

import builtins
import json
import re
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from server import config
from server.models import TestCase

_DOTTED = re.compile(r"^[A-Za-z_]\w*(\.[A-Za-z_]\w*)+$")
_IDENT = re.compile(r"^[A-Za-z_]\w*$")
_ALLOWED_EXC = {"ValueError", "TypeError", "ZeroDivisionError", "KeyError", "ArithmeticError", "Exception"}


def tests_dir() -> Path:
    d = config.artifacts_dir() / "tests"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _safe_name(s: str) -> str:
    return re.sub(r"\W+", "_", s).strip("_") or "case"


def _literal(v: Any) -> str:
    """Repr Python d'une valeur JSON (pas d'exécution de code arbitraire)."""
    json.dumps(v)  # lève si non sérialisable
    return repr(v)


_HTTP_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE"}


def _is_http(tc: TestCase) -> bool:
    """Cas « API HTTP » : target = module.app (application ASGI), inputs = {method, path[, json]}."""
    return tc.target.endswith(".app") and {"method", "path"} <= set(tc.inputs)


def _render_http(tc: TestCase, app: str) -> list[str]:
    method = str(tc.inputs["method"]).upper()
    path = str(tc.inputs["path"])
    if method not in _HTTP_METHODS or not path.startswith("/"):
        raise ValueError(f"{tc.id}: requête HTTP invalide ({method} {path!r})")
    body = tc.inputs.get("json")
    out = ["    from fastapi.testclient import TestClient",
           f"    response = TestClient({app}).request({method!r}, {path!r}, json={_literal(body)})"]
    exp = tc.expected
    if tc.field is None:  # attendu = code de statut HTTP
        if not isinstance(exp, int) or isinstance(exp, bool):
            raise ValueError(f"{tc.id}: sans 'field', expected doit être un code HTTP (ex. 200, 422)")
        return out + [f"    assert response.status_code == {exp!r}"]
    out += ["    assert response.status_code == 200", f"    result = response.json()[{_literal(tc.field)}]"]
    if isinstance(exp, int | float) and not isinstance(exp, bool):
        tol = tc.tolerance if tc.tolerance is not None else 1e-6
        return out + [f"    assert result == pytest.approx({_literal(exp)}, abs={tol!r})"]
    return out + [f"    assert result == {_literal(exp)}"]


def render_case(tc: TestCase) -> str:
    if not _DOTTED.match(tc.target):
        raise ValueError(f"{tc.id}: target invalide {tc.target!r} (attendu module.fonction)")
    for k in tc.inputs:
        if not _IDENT.match(k):
            raise ValueError(f"{tc.id}: nom d'argument invalide {k!r}")
    module, func = tc.target.rsplit(".", 1)
    marks = "".join(f'@pytest.mark.req("{r}")\n' for r in tc.req_ids)
    trace = ", ".join(tc.req_ids) or "AUCUNE (test orphelin)"
    doc = f"{tc.id} [{tc.technique.value}] {tc.description}".strip().replace('"""', "'")
    call = f"{func}(**{_literal(tc.inputs)})"
    lines = [f"{marks}def test_{_safe_name(tc.id)}():",
             f'    """{doc}\n\n    Traçabilité : {trace}\n    """',
             f"    from {module} import {func}"]
    exp = tc.expected
    if _is_http(tc):
        return "\n".join(lines + _render_http(tc, func)) + "\n"
    if isinstance(exp, dict) and set(exp) == {"raises"}:
        exc = str(exp["raises"])
        if exc not in _ALLOWED_EXC or not hasattr(builtins, exc):
            raise ValueError(f"{tc.id}: exception non autorisée {exc!r}")
        lines += [f"    with pytest.raises({exc}):", f"        {call}"]
    else:
        lines.append(f"    result = {call}")
        if tc.field is not None:
            lines.append(f"    result = result[{_literal(tc.field)}]")
        if isinstance(exp, bool) or exp is None or isinstance(exp, str):
            lines.append(f"    assert result == {_literal(exp)}")
        elif isinstance(exp, int | float):
            tol = tc.tolerance if tc.tolerance is not None else 1e-6
            lines.append(f"    assert result == pytest.approx({_literal(exp)}, abs={tol!r})")
        else:
            lines.append(f"    assert result == {_literal(exp)}")
    return "\n".join(lines) + "\n"


def write_test_suite(cases: list[dict], suite_name: str = "generated", property_code: str | None = None,
                     append: bool = False) -> dict:
    name = _safe_name(suite_name)
    d = tests_dir()
    cases_path = d / f"{name}_cases.json"
    parsed = [TestCase(**c) for c in cases]
    if append and cases_path.exists():
        old = [TestCase(**c) for c in json.loads(cases_path.read_text(encoding="utf-8"))]
        known = {c.id for c in parsed}
        parsed = [c for c in old if c.id not in known] + parsed
    ids = [c.id for c in parsed]
    if len(ids) != len(set(ids)):
        raise ValueError("identifiants de cas de test dupliqués")
    fnames = [_safe_name(i) for i in ids]
    if len(fnames) != len(set(fnames)):
        dup = sorted({f for f in fnames if fnames.count(f) > 1})
        raise ValueError(f"identifiants qui donnent le même nom de test Python : {dup} (utiliser [A-Za-z0-9_-])")
    body = [f'"""Suite générée par TestForge (write_test_suite) : {name}. Ne pas modifier à la main."""\n',
            "import pytest\n"]
    body += ["\n" + render_case(c) for c in parsed]
    path = d / f"test_{name}.py"
    code = "\n".join(body)
    compile(code, str(path), "exec")
    path.write_text(code, encoding="utf-8", newline="\n")
    cases_path.write_text(json.dumps([c.model_dump(mode="json") for c in parsed], ensure_ascii=False, indent=2),
                          encoding="utf-8", newline="\n")
    files = [str(path.relative_to(config.PROJECT_ROOT) if path.is_relative_to(config.PROJECT_ROOT) else path)]
    if property_code:
        compile(property_code, "props", "exec")
        ppath = d / f"test_{name}_props.py"
        ppath.write_text(property_code, encoding="utf-8", newline="\n")
        files.append(str(ppath))
    reqs = sorted({r for c in parsed for r in c.req_ids})
    return {"suite_dir": str(d), "files": files, "n_cases": len(parsed), "req_ids": reqs,
            "orphans": [c.id for c in parsed if not c.req_ids]}


def register(mcp: FastMCP) -> None:
    @mcp.tool(name="write_test_suite")
    def _wts(cases: list[dict], suite_name: str = "generated", property_code: str | None = None,
             append: bool = False) -> dict:
        """IMPLÉMENTATION — Écrit des cas de test structurés dans un fichier pytest (artifacts/tests/).

        Chaque test est taggé `@pytest.mark.req("REQ-xxx")` avec une docstring de traçabilité.
        Utiliser QUAND on dispose de cas concrets (entrées + résultat attendu) issus des outils de conception
        et qu'il faut les rendre exécutables. append=true ajoute à une suite existante (boucle anti-pesticide).
        NE PAS utiliser pour exécuter (run_tests) ni pour modifier le code du SUT (interdit).
        Cas : {"id": "TC-1", "req_ids": ["REQ-004"], "technique": "boundary",
               "target": "payroll_service.hours.gross_pay", "inputs": {"hours": 41, "rate": 20},
               "expected": 825, "tolerance": 0.01, "field": null, "description": "..."}.
        expected = valeur, ou {"raises": "ValueError"} ; field = clé si le résultat est un dict.
        Cas API HTTP : target = "payroll_service.api.app", inputs = {"method": "POST", "path": "/payslip",
        "json": {...}} ; expected = code HTTP attendu (200, 422), ou, avec field, la valeur du champ JSON.
        property_code = code renvoyé par generate_property_tests (écrit dans un fichier séparé).
        Exemple : {"cases": [{"id": "TC-1", "req_ids": ["REQ-001"], "target": "payroll_service.hours.validate_hours",
                   "inputs": {"hours": 61}, "expected": {"raises": "ValueError"}}], "suite_name": "hours"}
        """
        return write_test_suite(cases, suite_name, property_code, append)
