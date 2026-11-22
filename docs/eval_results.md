# Résultats de l'évaluation

_50 exécutions agrégées depuis `eval/results/results.jsonl` — régénérer : `uv run python tasks.py eval` (ou `python -m eval.run_eval --report-only`)._

Lecture : **Scripted** = politique de testeur expert codée en dur (choix d'outils déterministes, oracle tiré des exigences) — ce n'est pas un LLM, c'est une référence reproductible. **Ollama llama3.2** = petit LLM local (3 B) qui choisit réellement ses outils d'après leurs descriptions MCP. **Baseline** = un seul prompt « écris des tests pytest pour ce code » avec le code et les exigences, sans MCP ni boucle.

Les mesures de qualité portent sur la suite produite, rejouée contre la vérité terrain : référence saine (faux positifs) et 12 variantes contenant chacune un seul bug injecté ; le score de mutation est mesuré sur la référence saine (40 mutants, graine 0).

## 1. Agents + MCP vs baseline (scénario full_cycle)

| Système | n | Bugs injectés détectés (/12) | Faux positifs | Score de mutation (réf.) % | Exigences couvertes % | Tokens (entrée+sortie) | Coût $ | Appels d'outils |
|---|---|---|---|---|---|---|---|---|
| Scripted (playbook) — agents+MCP | 3 | 12.0 | 0.0 | 87.5 | 75.0 | 0 | 0.000 | 32 |


![Qualité](figures/quality.png)

## 2. Routage des outils

Précision = appels d'outils attendus ou acceptables / appels ; rappel = outils attendus appelés / attendus (ensembles définis dans `eval/scenarios.yaml`).

| Backend | Variante | Runs | Route correcte % | Précision routage | Rappel routage | Réussite % | Appels/scénario | Tokens/scénario | Coût $/scénario |
|---|---|---|---|---|---|---|---|---|---|
| scripted | full | 39 | 100 | 1.00 | 1.00 | 100 | 13.3 ± 11.8 | 0 | 0.000 |
| scripted | no_pesticide | 7 | 100 | 1.00 | 1.00 | 100 | 8.6 ± 7.6 | 0 | 0.000 |
| ollama | full | 4 | 75 | 0.25 ± 0.50 | 0.06 ± 0.12 | 0 | 2.0 ± 2.2 | 8709 ± 6038 | 0.000 |


![Routage](figures/routing.png)

### Détail par scénario (variante complète)

| Scénario | scripted : P / R / réussite | ollama : P / R / réussite |
|---|---|---|
| us_ambiguous | 1.00 / 1.00 / 100 % | 0.00 / 0.00 / 0 % |
| us_clarified | 1.00 / 1.00 / 100 % | 1.00 / 0.25 / 0 % |
| new_requirement | 1.00 / 1.00 / 100 % | n/a |
| fix_def3 | 1.00 / 1.00 / 100 % | n/a |
| fix_def1 | 1.00 / 1.00 / 100 % | n/a |
| fix_not_applied | 1.00 / 1.00 / 100 % | n/a |
| tests_pass | 1.00 / 1.00 / 100 % | n/a |
| where | 1.00 / 1.00 / 100 % | n/a |
| where_budget | 1.00 / 1.00 / 100 % | n/a |
| release | 1.00 / 1.00 / 100 % | n/a |
| release_critical | 1.00 / 1.00 / 100 % | n/a |
| failure | 1.00 / 1.00 / 100 % | n/a |
| full_cycle | 1.00 / 1.00 / 100 % | n/a |


## 3. Ablations

(a) `no_pesticide` : sans boucle mutation → tests ciblés ; (b) `no_assess_risk` : outil de risque retiré ; (c) `minimal_desc` : descriptions MCP réduites à « Outil <nom>. ». Avec le backend scripted, (c) est sans effet par construction (la politique ignore les descriptions) : seule la ligne LLM est informative.

### Backend scripted

| Variante | Précision | Rappel | Réussite % | Bugs (full_cycle) | Mutation réf. (full_cycle) % | Appels |
|---|---|---|---|---|---|---|
| full | 1.00 | 1.00 | 100 | 12.0 | 87.5 | 15.1 ± 12.2 |
| no_pesticide | 1.00 | 1.00 | 100 | 6.0 | 60.0 | 8.6 ± 7.6 |

