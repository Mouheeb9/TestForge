"""Resources MCP : exigences et produits d'activité (lecture du détail sans le renvoyer dans chaque outil)."""

from __future__ import annotations

import json

from mcp.server.fastmcp import FastMCP

from server import config
from server.models import load_json, load_requirements


def _dump(x: object) -> str:
    return json.dumps(x, ensure_ascii=False, indent=2, default=str)


def _artifact(name: str) -> str:
    data = load_json(name)
    return _dump(data) if data is not None else _dump({"absent": name, "hint": "lancer l'outil qui le produit"})


def register(mcp: FastMCP) -> None:
    @mcp.resource("req://all", mime_type="application/json")
    def req_all() -> str:
        """Toutes les exigences (id, criticité, texte)."""
        return _dump([r.model_dump() for r in load_requirements()])

    @mcp.resource("req://{req_id}", mime_type="application/json")
    def req_one(req_id: str) -> str:
        """Une exigence par identifiant (ex. req://REQ-004)."""
        for r in load_requirements():
            if r.id == req_id:
                return _dump(r.model_dump())
        return _dump({"error": f"exigence inconnue {req_id}"})

    @mcp.resource("artifact://test_plan", mime_type="application/json")
    def test_plan() -> str:
        """Plan de test produit par assess_risk."""
        return _artifact("test_plan.json")

    @mcp.resource("artifact://defects", mime_type="application/json")
    def defects() -> str:
        """Défauts enregistrés (triage_failure, confirm_fix, root_cause_5whys)."""
        return _artifact("defects.json")

    @mcp.resource("artifact://coverage/latest", mime_type="application/json")
    def coverage() -> str:
        """Dernière mesure de couverture (run_coverage)."""
        return _artifact("coverage/latest.json")

    @mcp.resource("artifact://mutation/latest", mime_type="application/json")
    def mutation() -> str:
        """Dernier score de mutation avec tous les survivants (mutation_score)."""
        return _artifact("mutation/latest.json")

    @mcp.resource("artifact://runs/latest", mime_type="application/json")
    def run_latest() -> str:
        """Résultat complet de la dernière exécution (run_tests)."""
        return _artifact("runs/latest.json")

    @mcp.resource("artifact://traceability", mime_type="application/json")
    def trace() -> str:
        """Matrice de traçabilité complète (traceability_matrix)."""
        return _artifact("traceability.json")

    @mcp.resource("artifact://report", mime_type="text/markdown")
    def report() -> str:
        """Rapport de synthèse des tests (generate_report)."""
        p = config.artifacts_dir() / "test_summary_report.md"
        return p.read_text(encoding="utf-8") if p.exists() else "# Rapport absent : lancer generate_report"
