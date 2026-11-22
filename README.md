# TestForge MCP — un « atelier de test » MCP piloté par des agents IA

Projet du module **Vérification et test logiciel** (ENISO, IA-3, 2026-2027) — Chapitre 1 : fondamentaux des tests.

Un **serveur MCP** expose une boîte à outils de test logiciel **organisée selon le processus de test ISTQB**
(planification → analyse → conception → implémentation → exécution → critères de sortie → clôture). Des
**agents LLM** reçoivent un besoin en langage naturel (« j'ai corrigé DEF-3 », « on livre vendredi, suis-je
prêt ? »), découvrent les outils via MCP, choisissent les bons et les enchaînent jusqu'aux critères de sortie.

```
                    ┌─────────────────────────────────────────┐
  Besoin (texte) ──▶│  CLIENT : orchestrateur d'agents (LLM)  │
                    │  Planner → Analyst → Designer → Runner  │
                    │              ↘  Critic (indépendant)    │
                    └───────────────┬─────────────────────────┘
                                    │ MCP (stdio, JSON-RPC)
                    ┌───────────────▼─────────────────────────┐
                    │  SERVEUR MCP « testforge » (21 outils)   │
                    │  planification · analyse · conception ·  │
                    │  implémentation · exécution · évaluation │
                    │  · clôture  + resources + prompts        │
                    └───────────────┬─────────────────────────┘
                                    │ sous-processus pytest / git / fichiers
                    ┌───────────────▼─────────────────────────┐
                    │  SUT : payroll_service (paie)            │
                    │  requirements.md + bugs.yaml (vérité)    │
                    └─────────────────────────────────────────┘
```

## Démarrage rapide

```bash
uv sync                                   # Python 3.11+, installe tout
uv run python tasks.py demo               # les 3 scénarios de démo (ou : make demo)
uv run python tasks.py tools              # liste des outils MCP
uv run python -m client.cli "Où tester en priorité ?"
uv run python -m client.cli "J'ai corrigé DEF-3, que dois-je refaire ?" --profile standard
uv run python tasks.py test               # 74 tests (outils, serveur MCP, agents)
uv run python tasks.py eval               # évaluation complète -> docs/eval_results.md
```

**Backends LLM** (`--llm` ou variable `TF_LLM`) :

| Backend | Quand | Remarque |
|---|---|---|
| `anthropic` | `ANTHROPIC_API_KEY` présent (`auto` le choisit) | modèle `TF_MODEL` (défaut `claude-opus-5-5`), thinking adaptatif, effort `TF_EFFORT` |
| `ollama` | Ollama local (`OLLAMA_MODEL`, défaut `llama3.2`) | vrai LLM local, choisit ses outils d'après les descriptions |
| `scripted` | défaut sans clé | **testeur expert déterministe** (pas un LLM) : démo hors-ligne, tests, référence reproductible |

Copier `.env.example` pour configurer. Aucun secret n'est écrit dans le dépôt.

### Utiliser le serveur depuis un client MCP (Claude Desktop, Claude Code…)

```json
{ "mcpServers": { "testforge": {
    "command": "uv", "args": ["run", "python", "-m", "server.main"],
    "cwd": "<chemin>/testforge-mcp" } } }
```

## Ce qui est original

1. **Le serveur suit le processus ISTQB du cours** : chaque outil = une activité (voir le catalogue).
2. **Boucle fermée contre le paradoxe du pesticide (principe 5)** : `mutation_score` liste les mutants
   survivants → le Critic relance le Designer sur ces survivants (+ exigences non couvertes) → re-mesure.
3. **Test basé sur le risque (principes 2 et 4)** : `assess_risk` = complexité `radon` × churn `git` × criticité
   des exigences × historique de correctifs, avec répartition Pareto d'un budget de tests.
4. **Tester tôt (principe 3)** : `check_requirement_quality` détecte l'ambiguïté d'une user story *avant* le code
   (l'exemple « salaire / Product Owner » du cours) et produit les questions à poser au PO.
5. **Traçabilité bidirectionnelle automatique** exigence ↔ test ↔ résultat (marqueurs `@pytest.mark.req`).
6. **Évaluation contre une vérité terrain** : 12 bugs injectés connus, baseline « un seul prompt », ablations.

## Catalogue des outils MCP

| Activité | Outils |
|---|---|
| Planification | `assess_risk`, `describe_sut` |
| Analyse | `check_requirement_quality`, `extract_test_conditions` |
| Conception | `generate_boundary_values`, `generate_equivalence_classes`, `generate_decision_table`, `generate_pairwise`, `generate_property_tests` |
| Implémentation | `write_test_suite` (écrit uniquement dans `artifacts/tests/`) |
| Exécution | `run_tests`, `run_coverage`, `run_regression`, `confirm_fix`, `triage_failure` |
| Évaluation | `mutation_score` (mutateur AST maison), `traceability_matrix`, `exit_criteria_check` |
| Clôture | `root_cause_5whys`, `generate_report` |

Resources : `req://all`, `req://{id}`, `artifact://test_plan`, `artifact://defects`, `artifact://coverage/latest`,
`artifact://mutation/latest`, `artifact://runs/latest`, `artifact://traceability`, `artifact://report`.
Prompts : `full_test_cycle`, `retest_after_fix`, `release_readiness`.

Chaque description dit **quand utiliser / quand ne pas utiliser** l'outil, avec un exemple d'entrée : c'est ce
que lit le LLM pour router (l'ablation `minimal_desc` mesure son effet). Les outils sont **déterministes**
(aucun appel LLM côté serveur).

## Correspondance avec le cours

| Notion du chapitre 1 | Dans le projet |
|---|---|
| V&V | `check_requirement_quality` (validation : le bon système ?) ; `run_tests` + `traceability_matrix` (vérification) |
| Erreur → défaut → défaillance → effet | modèle `Defect` ; chaîne remplie par `root_cause_5whys` |
| Faux positifs / négatifs | `triage_failure` (vrai défaut / flaky / mauvais test) ; la mutation estime les faux négatifs |
| 7 principes | 1 : le rapport n'écrit jamais « correct » (garde-fou) ; 2/4 : `assess_risk` ; 3 : `check_requirement_quality` ; 5 : boucle mutation ; 6 : profils `low/standard/critical` ; 7 : exigences ambiguës signalées même si tout passe |
| Processus de test (7 activités) | catégories d'outils + machine à états de l'orchestrateur |
| Produits d'activité | `artifacts/` : plan, conditions, cas, résultats, couverture, mutation, défauts, traçabilité, rapport de synthèse |
| Confirmation vs régression | `confirm_fix` ; `run_regression` (tests impactés par `git diff`, régression vs échec préexistant) |
| Tester ≠ déboguer | les agents n'ont aucun outil d'écriture dans `sut/` |
| Indépendance du testeur | Critic séparé du Designer |

## Système sous test

`sut/` : service de paie hebdomadaire (heures sup. 25 %/50 %, prime d'ancienneté, cotisations plafonnées, impôt
progressif, arrondi, API FastAPI).

- `requirements.md` : REQ-001…015 (REQ-014 et REQ-015 volontairement ambiguës) + US-001 (la user story du cours).
- `reference/` (saine), `v1_buggy/` (générée par `build_buggy.py` depuis `bugs.yaml` : **12 bugs injectés**).
- `golden/` : suite dorée (52 tests) qui passe sur la référence et tue chacun des 12 bugs (`tasks.py truth`).
- `work/` : copie git avec historique synthétique (churn concentré sur `hours.py` / `tax.py`) ;
  `apply_fix.py DEF-n` y simule un correctif.

## Structure

```
server/   main.py, registry.py, models.py, runner.py, tools/*.py, mutation/mutator.py, resources.py, prompts.py
client/   mcp_session.py, llm.py, agents.py, orchestrator.py, scripted.py, spec_oracle.py, cli.py, demo.py
sut/      reference/, v1_buggy/, golden/, scripts/, requirements.md, bugs.yaml, defect_reports.yaml
eval/     scenarios.yaml (13 besoins), baseline.py, run_eval.py, truth.py, report.py
tests/    tests du projet (les outils sont testés aussi)
docs/     PROJET.md, DECISIONS.md, eval_results.md, RAPPORT.md, SOUTENANCE.md, figures/
```

## Résultats

Voir **[docs/eval_results.md](docs/eval_results.md)** (tableaux complets, écarts types, ablations) et
[docs/RAPPORT.md](docs/RAPPORT.md) §5. En bref (backend scripted, 3 répétitions) : 12/12 bugs injectés détectés,
0 faux positif, mutation 87,5 % sur la référence ; **sans la boucle anti-pesticide : 6/12 et 60 %**. LLM local
llama3.2 (3 B, 13 scénarios) : route correcte 87 %, précision 0,53, rappel 0,17, réussite 13 % ; baseline un seul
prompt : 0/12 bug, 13 faux positifs. Colonne Claude à produire avec une clé API.

## État d'avancement

| Phase | Statut |
|---|---|
| 0 Squelette | ✅ |
| 1 SUT + vérité terrain | ✅ |
| 2 Modèles | ✅ |
| 3 Conception | ✅ |
| 4 Implémentation / exécution | ✅ |
| 5 Mutation + traçabilité + critères de sortie | ✅ |
| 6 Analyse amont + planification | ✅ |
| 7 Clôture (5 pourquoi, rapport) + resources + prompts | ✅ |
| 8 Agents (Planner, Analyst, Designer, Runner, Critic) + orchestrateur + démo | ✅ |
| 9 Évaluation (agents+MCP vs baseline, ablations) | ✅ scripted complet · ✅ Ollama llama3.2 (1 répétition) · Claude à lancer (clé API) |
| 10 Finitions (README, tasks/Makefile, CI, rapport) | ✅ |

## Limites connues

- SUT petit et synthétique ; heuristiques d'ambiguïté lexicales (FR/EN).
- Le backend `scripted` n'est pas un LLM : il sert de référence haute reproductible, pas de preuve.
- Sans clé API, l'évaluation LLM utilise un petit modèle local (llama3.2, 3 B) : les chiffres « LLM » sont
  ceux de ce modèle ; relancer `tasks.py eval` avec `ANTHROPIC_API_KEY` pour la colonne Claude.
- Le score de mutation mesuré par les agents porte sur la cible buggée : les tests déjà rouges ne comptent pas
  (voir `docs/DECISIONS.md`, D15/D26) ; l'évaluation le mesure aussi sur la référence saine.
