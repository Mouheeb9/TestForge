"""Point d'entrée du serveur MCP « testforge » (transport stdio).

Lancement : ``python -m server.main``
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

mcp = FastMCP(
    "testforge",
    log_level="WARNING",
    instructions=(
        "Atelier de test logiciel organisé selon le processus ISTQB : planification, analyse, "
        "conception, implémentation, exécution, évaluation des critères de sortie, clôture. "
        "Les outils sont déterministes. Aucun outil ne modifie le code du système sous test."
    ),
)


@mcp.tool()
def ping() -> str:
    """Vérifie que le serveur répond. Utiliser uniquement pour un test de connexion ; ne fait rien d'autre.

    Exemple : ping() -> "pong"
    """
    return "pong"


def _register_all() -> None:
    from server import registry

    registry.register(mcp)


_register_all()


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
