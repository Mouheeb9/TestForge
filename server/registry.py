"""Enregistre les outils, resources et prompts de chaque activité du processus de test."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP


def register(mcp: FastMCP) -> None:
    import importlib

    for name in (
        "server.tools.planning",
        "server.tools.analysis",
        "server.tools.design",
        "server.tools.implementation",
        "server.tools.execution",
        "server.tools.evaluation",
        "server.tools.closure",
        "server.resources",
        "server.prompts",
    ):
        try:
            mod = importlib.import_module(name)
        except ModuleNotFoundError as exc:  # phase pas encore implémentée
            if exc.name == name:
                continue
            raise
        mod.register(mcp)
