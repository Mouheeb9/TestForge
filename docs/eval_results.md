# Résultats de l'évaluation

_5 exécutions agrégées depuis `eval/results/results.jsonl` — régénérer : `uv run python tasks.py eval` (ou `python -m eval.run_eval --report-only`)._

Lecture : **Scripted** = politique de testeur expert codée en dur (choix d'outils déterministes, oracle tiré des exigences) — ce n'est pas un LLM, c'est une référence reproductible. **Ollama llama3.2** = petit LLM local (3 B) qui choisit réellement ses outils d'après leurs descriptions MCP. **Baseline** = un seul prompt « écris des tests pytest pour ce code » avec le code et les exigences, sans MCP ni boucle.

Les mesures de qualité portent sur la suite produite, rejouée contre la vérité terrain : référence saine (faux positifs) et 12 variantes contenant chacune un seul bug injecté ; le score de mutation est mesuré sur la référence saine (40 mutants, graine 0).

## 1. Agents + MCP vs baseline (scénario full_cycle)

| Système | n | Bugs injectés détectés (/12) | Faux positifs | Score de mutation (réf.) % | Exigences couvertes % | Tokens (entrée+sortie) | Coût $ | Appels d'outils |
|---|---|---|---|---|---|---|---|---|
| Scripted (playbook) — agents+MCP | 1 | 12.0 | 0.0 | 87.5 | 75.0 | 0 | 0.000 | 32 |


![Qualité](figures/quality.png)

## 2. Routage des outils

Précision = appels d'outils attendus ou acceptables / appels ; rappel = outils attendus appelés / attendus (ensembles définis dans `eval/scenarios.yaml`).

| Backend | Variante | Runs | Route correcte % | Précision routage | Rappel routage | Réussite % | Appels/scénario | Tokens/scénario | Coût $/scénario |
|---|---|---|---|---|---|---|---|---|---|
| scripted | full | 5 | 100 | 1.00 | 1.00 | 100 | 9.2 ± 13.0 | 0 | 0.000 |


![Routage](figures/routing.png)

### Détail par scénario (variante complète)

| Scénario | scripted : P / R / réussite |
|---|---|
| us_ambiguous | 1.00 / 1.00 / 100 % |
| fix_def3 | 1.00 / 1.00 / 100 % |
| where | 1.00 / 1.00 / 100 % |
| failure | 1.00 / 1.00 / 100 % |
| full_cycle | 1.00 / 1.00 / 100 % |


## 3. Ablations

(a) `no_pesticide` : sans boucle mutation → tests ciblés ; (b) `no_assess_risk` : outil de risque retiré ; (c) `minimal_desc` : descriptions MCP réduites à « Outil <nom>. ». Avec le backend scripted, (c) est sans effet par construction (la politique ignore les descriptions) : seule la ligne LLM est informative.

_Pas d'ablation exécutée._
