# Règles de travail
- Suivre les phases du document PROJET (`docs/PROJET.md`) dans l'ordre. Une phase = un commit au format `phase-N: résumé`.
- Ne jamais passer à la phase suivante si la condition « Done when » n'est pas vérifiée par une commande exécutée (pytest, script). Afficher la sortie.
- Écrire les tests d'un outil AVANT ou avec l'outil (TDD). Les outils du serveur sont déterministes : pas d'appel LLM dans server/ (sauf option documentée).
- Les descriptions des outils MCP sont du produit : chacune dit quand utiliser et quand NE PAS utiliser l'outil, avec un exemple d'entrée.
- Ne jamais donner aux agents un outil qui écrit dans sut/. Le SUT est en lecture seule pour eux.
- Aucun secret en dur ; lire ANTHROPIC_API_KEY depuis l'environnement. Fournir `.env.example`.
- Si un choix est ambigu, prendre la décision la plus simple, la noter dans docs/DECISIONS.md, et continuer sans poser de question.
- Utiliser des sous-agents pour paralléliser les phases indépendantes (ex. phase 3 outils de conception, phase 6 analyse) puis relire et fusionner.
- Fin de chaque phase : mettre à jour README (état d'avancement) et lancer ruff + pytest.

# Commandes
- `uv sync` — installer ; `uv run pytest` — tests ; `uv run ruff check .` — lint
- `uv run python tasks.py <demo|eval|test|lint>` — équivalent de `make` (make absent sous Windows)
