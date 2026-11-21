# Journal des décisions

| # | Décision | Raison |
|---|---|---|
| D1 | `mcp>=1.2,<2` épinglé | Le SDK `mcp` 2.x a renommé `FastMCP` en `MCPServer` ; le document de projet cible l'API `FastMCP` (1.x), stable et documentée. |
| D2 | `uv` comme gestionnaire d'environnement | Disponible sur la machine, rapide, lockfile reproductible. |
| D3 | `Makefile` + `tasks.py` équivalent | `make` n'est pas installé sous Windows ; `uv run python tasks.py demo` fait la même chose. |
| D4 | Le serveur log en `WARNING` | Évite de polluer stderr à chaque requête MCP. |
