# TestForge MCP — Un serveur MCP « Atelier de test » piloté par des agents IA

> Projet du module **Vérification et test logiciel** (ENISO, IA-3, 2026-2027).
> Référence : Chapitre 1 — Fondamentaux des tests (7 principes, processus de test en 7 activités, traçabilité, V&V, cause racine).
> Document destiné à être donné tel quel à Claude Code.

---

## 1. L'idée en 5 lignes

On construit un **serveur MCP** qui expose une **boîte à outils de test logiciel** (analyse d'exigences, conception de cas de test, exécution, couverture, mutation, traçabilité, cause racine, rapport). Côté client, des **agents LLM** reçoivent un *besoin de test* en langage naturel (« j'ai corrigé le bug #12 », « cette user story est prête, teste-la », « on livre vendredi, suis-je prêt ? »), **découvrent les outils via MCP, choisissent les bons, les enchaînent**, et bouclent jusqu'à ce que les **critères de sortie** soient atteints.

**Ce qui est original (à défendre à l'oral) :**

1. **Le serveur MCP est organisé selon le processus de test ISTQB du cours** (planification → analyse → conception → implémentation → exécution → évaluation des critères de sortie → clôture). Chaque outil = une activité du cours. Peu de projets « IA + test » collent au cours à ce point.
2. **Boucle fermée contre le paradoxe du pesticide (principe 5)** : le score de mutation révèle les mutants survivants → l'agent génère des tests ciblés sur ces survivants → on re-mesure. Les tests *évoluent* au lieu de se répéter.
3. **Test basé sur le risque + regroupement des défauts (principes 2 et 4)** : un outil calcule les « hotspots » (complexité × churn git × criticité) pour que l'agent concentre l'effort sur les 20 % de modules qui portent 80 % des défauts, plutôt que de tout tester (impossible, principe 2).
4. **Tester tôt (principe 3)** : un outil de *static testing* détecte l'ambiguïté dans une user story **avant** le code (c'est exactement l'exemple « salaire / Product Owner » du cours : erreur → défaut → défaillance → effet).
5. **Traçabilité bidirectionnelle automatique** exigence ↔ cas de test ↔ résultat, générée à partir des artefacts réels, avec détection des exigences non couvertes.
6. **Évaluation scientifique** : on compare l'agent+MCP à une baseline « un seul prompt LLM : écris des tests » sur des programmes avec bugs injectés connus. Métriques : bugs trouvés, score de mutation, couverture d'exigences, **précision du choix d'outil**, coût en tokens.

---

## 2. Correspondance avec le cours (à reprendre dans le rapport)

| Notion du cours (Chap. 1) | Où dans le projet |
|---|---|
| V&V (vérification vs validation) | `check_requirement_quality` (validation : bon système ?) ; `run_tests` + `traceability_matrix` (vérification : conforme à la spec ?) |
| Erreur → Défaut → Défaillance → Anomalie | Modèle de données `Defect` (champs `error_origin`, `fault_location`, `failure_observed`) |
| Faux positifs / faux négatifs | Outil `triage_failure` classe un test rouge : vrai défaut / test fragile (faux positif) ; mutation score estime les faux négatifs |
| Analyse des causes racines, 5 pourquoi | Outil `root_cause_5whys` |
| 7 principes du test | Chaque principe → un mécanisme (voir §3) |
| Processus de test : planification, pilotage, analyse, conception, implémentation, exécution, critères de sortie, clôture | Catégories d'outils + machine à états de l'orchestrateur |
| Produits d'activité (plan, conditions, cas, données, logs, rapport de défauts, rapport de synthèse) | Fichiers générés dans `artifacts/` (JSON + Markdown) |
| Traçabilité bidirectionnelle | `traceability_matrix` |
| Test de confirmation vs régression | `confirm_fix` et `run_regression` (tests impactés via `git diff`) |
| Tester ≠ déboguer | L'agent *teste et diagnostique* ; il ne corrige **jamais** le code sous test (garde-fou) |
| Indépendance du testeur | Agent « Critic » séparé de l'agent « Designer » |
| Test exploratoire, valeurs limites, TDD/ATDD | `generate_boundary_values`, `generate_exploratory_charter`, mode ATDD (tests d'acceptation depuis user story) |

---

## 3. Les 7 principes → mécanismes

| Principe | Mécanisme |
|---|---|
| 1. Les tests montrent la présence de défauts, pas leur absence | Le rapport final n'écrit jamais « correct » : il écrit « aucun défaut trouvé, mutation score X %, risque résiduel Y » |
| 2. Tests exhaustifs impossibles | `assess_risk` + budget de tests priorisé |
| 3. Tester tôt | `check_requirement_quality` sur les user stories avant le code |
| 4. Regroupement des défauts | Hotspots (complexité + churn + historique de défauts) |
| 5. Paradoxe du pesticide | Boucle mutation → tests ciblés sur survivants |
| 6. Dépendance au contexte | Profil de criticité (`low`/`standard`/`critical`) change les techniques et les seuils de sortie |
| 7. Illusion de l'absence d'erreurs | Outil de validation : relit les exigences et signale les besoins non exprimés / user story ambiguë même si 100 % des tests passent |

---

## 4. Architecture

```
                    ┌─────────────────────────────────────────┐
  Besoin (texte) ──▶│  CLIENT : Orchestrateur d'agents (LLM)  │
                    │  Planner → Analyst → Designer → Runner  │
                    │              ↘  Critic (indépendant)    │
                    └───────────────┬─────────────────────────┘
                                    │ MCP (stdio, JSON-RPC)
                                    │ list_tools / call_tool / resources / prompts
                    ┌───────────────▼─────────────────────────┐
                    │  SERVEUR MCP « testforge »               │
                    │  ┌─ Planification : assess_risk          │
                    │  ├─ Analyse : check_requirement_quality, │
                    │  │            extract_test_conditions    │
                    │  ├─ Conception : boundary / equivalence /│
                    │  │   decision_table / pairwise / property│
                    │  ├─ Implémentation : write_test_suite    │
                    │  ├─ Exécution : run_tests, run_coverage, │
                    │  │   run_regression, confirm_fix,        │
                    │  │   triage_failure                      │
                    │  ├─ Évaluation : mutation_score,         │
                    │  │   traceability_matrix, exit_criteria  │
                    │  └─ Clôture : root_cause_5whys, report   │
                    │  Resources : requirements, artifacts     │
                    │  Prompts : full_test_cycle, retest_fix   │
                    └───────────────┬─────────────────────────┘
                                    │ subprocess / fichiers
                    ┌───────────────▼─────────────────────────┐
                    │  SUT (système sous test) : payroll-service│
                    │  + requirements.md + bugs.yaml (vérité)  │
                    └─────────────────────────────────────────┘
```

**Décision de conception importante :** les outils du serveur sont **déterministes** (pas de LLM dedans) pour être reproductibles et mesurables ; le LLM vit uniquement côté agents. Seule exception acceptable : `check_requirement_quality` peut avoir un mode heuristique (regex/lexique : « rapidement », « etc. », « convenable », absence de critère mesurable) **et** un mode LLM optionnel.

---

## 5. Catalogue des outils MCP

Chaque outil : description claire (c'est elle que le LLM lit pour choisir !), schéma d'entrée typé, sortie JSON structurée. Les **descriptions doivent dire quand utiliser l'outil ET quand ne pas l'utiliser** — c'est le cœur de la qualité du routage.

| Outil | Entrée | Sortie | Activité du cours |
|---|---|---|---|
| `assess_risk` | `repo_path`, `profile` | Modules classés par score (complexité cyclomatique `radon` × churn `git log` × criticité) + budget de tests suggéré | Planification / principes 2, 4 |
| `check_requirement_quality` | texte d'une exigence/user story | Liste de problèmes : ambiguïté, non-testable, critère d'acceptation manquant, terme vague ; score 0-100 | Analyse / principe 3, 7 |
| `extract_test_conditions` | exigence(s) | Conditions de test priorisées, chacune liée à un `REQ-id` | Analyse |
| `generate_boundary_values` | signature de fonction + domaine (min/max/types) | Valeurs limites (min-1, min, min+1, max-1, max, max+1) | Conception |
| `generate_equivalence_classes` | domaine d'entrée | Classes valides/invalides + représentants | Conception |
| `generate_decision_table` | règles métier (conditions → actions) | Table de décision complète + cas minimaux | Conception |
| `generate_pairwise` | paramètres + valeurs | Jeu de combinaisons pairwise | Conception |
| `generate_property_tests` | fonction + invariants | Tests `hypothesis` (ex : salaire net ≤ brut) | Conception |
| `write_test_suite` | cas de test structurés | Fichier pytest écrit dans `artifacts/tests/`, chaque test taggé `@pytest.mark.req("REQ-003")` | Implémentation |
| `run_tests` | chemin suite, sélection | Résultats structurés (passed/failed/errors, durée, traces) | Exécution |
| `run_coverage` | suite | % lignes/branches par fichier + lignes non couvertes | Exécution / évaluation |
| `run_regression` | `base_ref`, `head_ref` | Sélection des tests impactés par le `git diff` + résultat | Exécution (régression) |
| `confirm_fix` | `defect_id` | Rejoue le test qui avait échoué + voisins ; verdict confirmé / non corrigé | Exécution (confirmation) |
| `triage_failure` | un échec de test | `real_defect` / `flaky` / `bad_test` (rejoue N fois, vérifie l'oracle) | Faux positifs |
| `mutation_score` | module + suite | Score + **liste des mutants survivants** (ligne, opérateur, diff) | Évaluation / principe 5 |
| `traceability_matrix` | `requirements.md` + tags des tests + résultats | Matrice REQ ↔ tests ↔ statut ; exigences non couvertes | Conception + évaluation |
| `exit_criteria_check` | profil + métriques | Go / No-go motivé (couverture, mutation, REQ couvertes, défauts critiques ouverts) | Évaluation des critères de sortie |
| `root_cause_5whys` | défaut | Gabarit structuré des 5 pourquoi + classification erreur/défaut/défaillance ; l'agent le remplit | Clôture / cause racine |
| `generate_report` | tous les artefacts | `test_summary_report.md` (rapport de synthèse du cours) | Clôture |

**Resources MCP** : `req://all`, `req://{id}`, `artifact://test_plan`, `artifact://defects`, `artifact://coverage/latest`.
**Prompts MCP** : `full_test_cycle(sut_path, profile)`, `retest_after_fix(defect_id)`, `release_readiness()`.

---

## 6. Les agents (client)

Orchestrateur simple et lisible (boucle tool-use du SDK Anthropic + client MCP officiel). Pas de framework lourd obligatoire ; LangGraph est un bonus facultatif.

| Agent | Rôle | Outils qu'il a le droit d'utiliser |
|---|---|---|
| **Planner** | Transforme le besoin en objectif de test, choisit le profil de criticité, ordonne les étapes | `assess_risk`, resources |
| **Analyst** | Qualité des exigences, conditions de test | `check_requirement_quality`, `extract_test_conditions` |
| **Designer** | Choisit la/les techniques adaptées et génère les cas | `generate_*`, `write_test_suite` |
| **Runner** | Exécute, mesure, rejoue | `run_*`, `confirm_fix`, `triage_failure`, `mutation_score` |
| **Critic** (indépendant) | Relit le travail du Designer, cherche des trous (indépendance du testeur) et lance la boucle anti-pesticide | `traceability_matrix`, `mutation_score`, `exit_criteria_check` |

**Routage par le besoin (le cœur de la démo) :**

| Besoin utilisateur | Chaîne attendue |
|---|---|
| « Voici une nouvelle user story » | `check_requirement_quality` → (si ok) `extract_test_conditions` → `generate_*` → `write_test_suite` |
| « J'ai corrigé le bug DEF-3 » | `confirm_fix` → `run_regression` → `traceability_matrix` |
| « Mes tests passent tous, suis-je tranquille ? » | `mutation_score` → boucle ciblée sur survivants (principe 5) |
| « Où tester en priorité ? » | `assess_risk` |
| « On livre vendredi » | `run_tests` + `run_coverage` + `mutation_score` + `traceability_matrix` → `exit_criteria_check` → `generate_report` |
| Un test échoue | `triage_failure` → si vrai défaut `root_cause_5whys` |

**Garde-fous :** budget max d'itérations (ex. 25 appels d'outils), l'agent n'a **aucun** outil d'écriture dans le code du SUT, journalisation complète de chaque appel (outil, args, durée, tokens) dans `logs/trace.jsonl` — indispensable pour mesurer la précision du routage.

---

## 7. Système sous test (SUT) fourni avec le projet

`sut/payroll_service/` — petit service Python (FastAPI + fonctions pures) de **calcul de salaire**, volontairement riche en cas limites et lié à l'exemple du cours :

- heures normales / supplémentaires (seuil 40 h, majoration 25 % puis 50 % au-delà de 48 h),
- tranches d'impôt progressives,
- cotisations avec plafond,
- prime d'ancienneté (paliers 2 / 5 / 10 ans),
- arrondi monétaire.

Fichiers de vérité :
- `sut/requirements.md` : ~15 exigences `REQ-001…` dont **2 volontairement ambiguës** (pour `check_requirement_quality`) et 1 user story « calcul du salaire » ambiguë, copie de l'exemple du cours.
- `sut/bugs.yaml` : **12 bugs injectés** (off-by-one sur le seuil, `>` au lieu de `>=`, arrondi, plafond ignoré, division par zéro, etc.), chacun avec `req_id`, fichier, ligne, type. Servent de **vérité terrain** pour évaluer.
- Deux versions : `v1_buggy/` (bugs actifs) et un script `apply_fix.py DEF-n` pour simuler une correction (test de confirmation).
- Un historique git **synthétique** (script qui crée des commits avec churn inégal) pour que `assess_risk` ait de quoi travailler.

---

## 8. Stack

- Python 3.11+, `uv` ou `venv`
- **MCP** : SDK officiel `mcp` (`from mcp.server.fastmcp import FastMCP`), transport **stdio**
- Tests : `pytest`, `pytest-json-report`, `coverage`, `hypothesis`
- Analyse : `radon` (complexité), `gitpython` ou `subprocess git`
- **Mutation : écrire un petit mutateur maison basé sur `ast`** (remplacement d'opérateurs `< ↔ <=`, `+ ↔ -`, `and ↔ or`, constantes ±1, suppression de `return`). Raison : `mutmut` v3 est capricieux à intégrer en sous-processus ; un mutateur maison est contrôlable, rapide sur un petit SUT et se justifie dans le rapport. `cosmic-ray` = alternative.
- LLM : SDK `anthropic` (clé via `ANTHROPIC_API_KEY`, modèle configurable via variable `TF_MODEL`) ; fallback local possible (Ollama) via une interface `LLMClient` abstraite
- Évaluation : `pandas`, `matplotlib`
- Qualité : `ruff`, `mypy` (léger), CI GitHub Actions

---

## 9. Structure du dépôt

```
testforge-mcp/
├── README.md
├── CLAUDE.md                  # règles de travail pour Claude Code (voir §12)
├── pyproject.toml
├── server/
│   ├── main.py                # FastMCP, enregistrement des outils
│   ├── tools/
│   │   ├── planning.py        # assess_risk
│   │   ├── analysis.py        # check_requirement_quality, extract_test_conditions
│   │   ├── design.py          # boundary, equivalence, decision_table, pairwise, property
│   │   ├── implementation.py  # write_test_suite
│   │   ├── execution.py       # run_tests, run_coverage, run_regression, confirm_fix, triage_failure
│   │   ├── evaluation.py      # mutation_score, traceability_matrix, exit_criteria_check
│   │   └── closure.py         # root_cause_5whys, generate_report
│   ├── mutation/              # mutateur AST
│   ├── models.py              # pydantic : Requirement, TestCase, Defect, RunResult...
│   └── resources.py / prompts.py
├── client/
│   ├── mcp_session.py         # connexion stdio + conversion tools MCP → tools Anthropic
│   ├── agents.py              # Planner, Analyst, Designer, Runner, Critic
│   ├── orchestrator.py        # boucle, budgets, machine à états
│   ├── llm.py                 # LLMClient abstrait
│   └── cli.py                 # `python -m client.cli "besoin..."`
├── sut/payroll_service/ ...   # §7
├── artifacts/                 # sorties générées (plan, tests, rapports)
├── logs/trace.jsonl
├── eval/
│   ├── scenarios.yaml         # besoins + chaîne d'outils attendue + résultat attendu
│   ├── baseline.py            # 1 prompt LLM sans MCP
│   ├── run_eval.py
│   └── report.ipynb|py        # tableaux et graphiques
├── tests/                     # tests DU PROJET (les outils sont testés aussi !)
└── docs/                      # rapport, schémas, captures
```

---

## 10. Implémentation pas à pas

Règle : **une phase = un commit (ou une PR) + sa condition « Done when »**. Ne passer à la suivante que si la condition est vraie.

### Phase 0 — Squelette (≈ 30 min)
1. Créer le dépôt, `pyproject.toml`, environnement, `ruff`, `pytest`, `.gitignore`.
2. `server/main.py` avec un outil `ping` qui renvoie `"pong"`, lancé en stdio.
3. `client/mcp_session.py` : se connecte au serveur, `list_tools()`, appelle `ping`.
4. Un test `tests/test_smoke.py` qui lance serveur+client et vérifie `pong`.

**Done when** : `pytest` vert ; `python -m client.cli --list-tools` affiche `ping`.

### Phase 1 — Le SUT et sa vérité terrain (≈ 1 h)
1. Écrire `payroll_service` (fonctions pures dans `calc.py`, endpoints FastAPI minces dans `api.py`).
2. Écrire `requirements.md` (REQ-001…015) avec 2 exigences ambiguës et la user story du cours.
3. Écrire une version **saine** de référence (`sut/reference/`) et une version **buggée** avec 12 mutations manuelles, décrites dans `bugs.yaml`.
4. Script `apply_fix.py DEF-n` (applique le correctif d'un seul bug).
5. Script qui génère un historique git synthétique avec churn déséquilibré (80 % des commits sur 2 fichiers).
6. Écrire une **suite de tests de référence « dorée »** pour la version saine (sert uniquement à valider les outils, pas donnée aux agents).

**Done when** : la suite dorée passe à 100 % sur `reference/` et échoue sur chacun des 12 bugs (chaque bug tué par ≥ 1 test).

### Phase 2 — Modèles de données et artefacts (≈ 45 min)
1. `models.py` (pydantic) : `Requirement`, `TestCondition`, `TestCase` (id, req_ids, technique, inputs, expected, priority), `RunResult`, `Defect` (error_origin, fault, failure, severity, status), `Metrics`.
2. Lecture/écriture JSON dans `artifacts/`. Parser de `requirements.md` (format `REQ-xxx: texte`).

**Done when** : tests unitaires de sérialisation et de parsing verts.

### Phase 3 — Outils de conception déterministes (≈ 2 h)
Implémenter avec tests unitaires **chacun** :
1. `generate_boundary_values` (entiers, flottants avec pas, chaînes par longueur, dates).
2. `generate_equivalence_classes`.
3. `generate_decision_table` (entrée : règles en JSON ; sortie : toutes les combinaisons + réduction des cas redondants).
4. `generate_pairwise` (algorithme glouton ; vérifier que toute paire de valeurs apparaît au moins une fois).
5. `generate_property_tests` (gabarit `hypothesis` à partir d'invariants déclarés).
6. Enregistrer les 5 dans le serveur MCP avec **descriptions soignées** (quand l'utiliser / quand ne pas l'utiliser).

**Done when** : sur `hours_worked ∈ [0,60]`, boundary renvoie exactement -1, 0, 1, 59, 60, 61 ; pairwise sur 4 paramètres couvre 100 % des paires avec moins de combinaisons que le produit cartésien.

### Phase 4 — Implémentation et exécution (≈ 2 h)
1. `write_test_suite` : transforme des `TestCase` en fichier pytest, avec marqueur `@pytest.mark.req("REQ-00x")` et docstring de traçabilité.
2. `run_tests` : lance pytest en sous-processus avec timeout, parse `--json-report`, renvoie résultats structurés.
3. `run_coverage` : lignes + branches, liste des lignes non couvertes.
4. `run_regression` : `git diff base..head` → fichiers modifiés → tests impactés (par import/mapping simple) → exécution.
5. `triage_failure` : rejoue 3 fois (flaky ?), vérifie que l'attendu du test est cohérent avec le texte de l'exigence (heuristique) ; sortie `real_defect | flaky | bad_test` avec justification.
6. `confirm_fix` : rejoue le test lié à `defect_id` + ses voisins.

**Done when** : sur `v1_buggy`, une suite générée trouve ≥ 6 des 12 bugs ; sur `reference`, aucun faux positif ; `confirm_fix` passe au vert après `apply_fix.py DEF-1`.

### Phase 5 — Mutation et traçabilité (≈ 2 h) ⭐ cœur du projet
1. `server/mutation/` : visiteur `ast.NodeTransformer` générant des mutants (opérateurs de comparaison, arithmétiques, booléens, constantes ±1, `return` supprimé). Limiter le nombre (échantillonnage seedé) pour rester rapide.
2. `mutation_score` : pour chaque mutant, copie temporaire du module, exécution de la suite avec timeout, statut tué/survivant/timeout. Sortie : score + **diff exact des survivants** avec ligne et opérateur.
3. `traceability_matrix` : lit les tags `req`, les résultats, `requirements.md` ; sort la matrice, les REQ non couvertes, les tests orphelins (sans REQ).
4. `exit_criteria_check` : seuils selon profil (`low`: 60 % couverture, `standard`: 80 % + mutation 60 %, `critical`: 90 % + mutation 80 % + 100 % REQ couvertes + 0 défaut critique ouvert).

**Done when** : mutation score calculé de bout en bout sur le SUT ; au moins 1 survivant produit un diff lisible ; la matrice détecte une REQ volontairement non couverte.

### Phase 6 — Analyse amont et planification (≈ 1 h 30)
1. `check_requirement_quality` : heuristiques (lexique de termes vagues FR/EN, absence de nombre/unité mesurable, absence de critère d'acceptation, phrases passives sans acteur, « etc. »). Score + problèmes + reformulation suggérée optionnelle (laissée à l'agent).
2. `extract_test_conditions`.
3. `assess_risk` : `radon cc` + churn git + poids de criticité par module → score normalisé, top-N, répartition d'un budget de N tests (loi de Pareto).

**Done when** : les 2 exigences ambiguës + la user story du cours sont signalées ; `assess_risk` met les 2 fichiers à fort churn en tête.

### Phase 7 — Clôture (≈ 1 h)
1. `root_cause_5whys` : gabarit pydantic (5 niveaux) + classification erreur → défaut → défaillance → effet (comme l'exemple salaire du cours). L'outil valide la structure ; l'agent rédige le contenu.
2. `generate_report` : produit `test_summary_report.md` (objectifs, périmètre, métriques, défauts, couverture, mutation, traçabilité, risque résiduel, recommandation). Ne jamais écrire « le logiciel est correct » (principe 1).
3. Resources (`req://…`, `artifact://…`) et Prompts (`full_test_cycle`, `retest_after_fix`, `release_readiness`).

**Done when** : un rapport complet et lisible est généré à partir des artefacts d'une exécution précédente.

### Phase 8 — Les agents (≈ 3 h)
1. `llm.py` : interface `LLMClient.chat(messages, tools)` + implémentation Anthropic (boucle tool-use : tant que `stop_reason == "tool_use"`, exécuter via MCP et réinjecter).
2. `mcp_session.py` : convertit `tool.inputSchema` MCP → format outil Anthropic ; chaque appel journalisé dans `logs/trace.jsonl`.
3. `agents.py` : 5 agents = 5 prompts système + liste d'outils autorisés (filtre sur les noms). Les prompts imposent : choisir l'outil d'après la *description*, expliquer en une phrase pourquoi, ne jamais modifier le SUT.
4. `orchestrator.py` : machine à états Planner → Analyst → Designer → Runner → Critic ; le Critic peut renvoyer au Designer (max 3 boucles anti-pesticide) ; budget global d'appels ; arrêt quand `exit_criteria_check` = go ou budget épuisé.
5. `cli.py` : `python -m client.cli "J'ai corrigé DEF-3, que dois-je refaire ?" --profile standard`.

**Done when** : les 3 scénarios de démo (§11) tournent de bout en bout et produisent un rapport.

### Phase 9 — Évaluation (≈ 2 h) ⭐ ce qui fait la note
1. `eval/scenarios.yaml` : ≥ 12 besoins, chacun avec chaîne d'outils attendue (ensemble, pas ordre strict) et critère de réussite.
2. `eval/baseline.py` : un seul prompt « écris des tests pytest pour ce code » (sans MCP, sans boucle).
3. `eval/run_eval.py` : exécute agent+MCP et baseline, N = 3 répétitions chacun, ressort :
   - **bugs injectés détectés** (sur 12),
   - **mutation score**,
   - **REQ couvertes** (%),
   - **précision du routage** = outils appelés corrects / appelés ; **rappel** = outils attendus appelés / attendus,
   - **faux positifs** (tests rouges sur `reference/`),
   - tokens et coût par scénario, nombre d'appels d'outils.
4. Ablations : (a) sans boucle anti-pesticide, (b) sans `assess_risk`, (c) descriptions d'outils minimalistes vs soignées (montre l'importance des descriptions MCP).
5. Graphiques + tableau final dans `docs/`.

**Done when** : un tableau comparatif agent+MCP vs baseline avec écarts types, reproductible par `make eval`.

### Phase 10 — Finitions (≈ 1 h)
README avec GIF de démo, schéma d'architecture, `make demo`, CI (ruff + pytest sur le SUT et les outils), rapport PDF (plan en §13), diapos de soutenance.

**Done when** : un camarade clone le dépôt et lance `make demo` sans aide.

---

## 11. Scénarios de démo

1. **« Voici la user story du calcul de salaire »** → l'Analyst détecte l'ambiguïté (`check_requirement_quality`), l'agent s'arrête et liste les questions à poser au Product Owner *avant* de tester (principe 3, exemple du cours). Après une version clarifiée → conditions, valeurs limites, table de décision, suite pytest.
2. **« Mes tests passent à 100 %, je livre »** → `mutation_score` montre 58 %, 9 survivants ; le Critic relance le Designer sur les survivants ; le score monte à ~85 % ; 2 nouveaux bugs trouvés. Illustration directe du paradoxe du pesticide.
3. **« J'ai corrigé DEF-3 »** → `confirm_fix` → `run_regression` sur les seuls tests impactés → mise à jour de la matrice de traçabilité → `exit_criteria_check`.

---

## 12. Instructions pour Claude Code

Copier ce bloc dans `CLAUDE.md` à la racine du dépôt :

```markdown
# Règles de travail
- Suivre les phases du document PROJET dans l'ordre. Une phase = un commit au format `phase-N: résumé`.
- Ne jamais passer à la phase suivante si la condition « Done when » n'est pas vérifiée par une commande exécutée (pytest, script). Afficher la sortie.
- Écrire les tests d'un outil AVANT ou avec l'outil (TDD). Les outils du serveur sont déterministes : pas d'appel LLM dans server/ (sauf option documentée).
- Les descriptions des outils MCP sont du produit : chacune dit quand utiliser et quand NE PAS utiliser l'outil, avec un exemple d'entrée.
- Ne jamais donner aux agents un outil qui écrit dans sut/. Le SUT est en lecture seule pour eux.
- Aucun secret en dur ; lire ANTHROPIC_API_KEY depuis l'environnement. Fournir `.env.example`.
- Si un choix est ambigu, prendre la décision la plus simple, la noter dans docs/DECISIONS.md, et continuer sans poser de question.
- Utiliser des sous-agents pour paralléliser les phases indépendantes (ex. phase 3 outils de conception, phase 6 analyse) puis relire et fusionner.
- Fin de chaque phase : mettre à jour README (état d'avancement) et lancer ruff + pytest.
```

**Prompt de lancement à donner à Claude Code :**

> Lis `TESTFORGE_MCP_PROJET.md` en entier. Crée le dépôt `testforge-mcp` et implémente les phases 0 à 10 dans l'ordre, en respectant le CLAUDE.md du §12. Vérifie chaque condition « Done when » en exécutant réellement les commandes. Utilise des sous-agents pour paralléliser quand les phases sont indépendantes. Ne t'arrête pas pour poser des questions : décide, note dans docs/DECISIONS.md, continue. À la fin, lance `make eval` et produis le tableau comparatif.

---

## 13. Plan du rapport (≈ 15 pages)

1. Contexte et problématique (crise du logiciel, coût du test : 30 % / 50 % pour les logiciels critiques — chiffres du cours)
2. État de l'art bref : MCP, LLM pour la génération de tests, mutation testing
3. Conception : architecture, mapping processus ISTQB → outils, 7 principes → mécanismes
4. Implémentation : outils, mutateur, agents, garde-fous
5. Protocole d'évaluation et résultats (tableaux, ablations)
6. Discussion : limites (SUT petit, heuristiques d'ambiguïté, coût LLM, oracle de test), menaces à la validité
7. Conclusion et perspectives (autres langages, CI, outils communautaires MCP existants branchés sur le serveur)

---

## 14. Risques et plans B

| Risque | Plan B |
|---|---|
| Mutation trop lente | Échantillonner 40 mutants max, timeout 5 s par mutant, paralléliser avec `concurrent.futures` |
| L'agent choisit mal les outils | Améliorer les descriptions (c'est un résultat de l'ablation c) ; ajouter un exemple d'usage dans chaque description |
| Coût tokens | Cacher les sorties volumineuses dans `artifacts/` et ne renvoyer à l'agent qu'un résumé + chemin (les resources MCP servent à lire le détail) |
| Pas de clé API / quota | `LLMClient` local (Ollama) ou mode « replay » rejouant des traces enregistrées pour la démo |
| Sujet jugé trop large | Livrer le noyau minimal : phases 0-5 + 8 simplifiée + 9 sur 6 scénarios. Le reste est bonus |

---

## 15. Extensions possibles (si le temps le permet)

- Brancher un second serveur MCP existant (ex. GitHub, filesystem) pour montrer que l'agent compose plusieurs serveurs.
- Outil `generate_exploratory_charter` : charte de test exploratoire (mission, durée, zones à risque issues d'`assess_risk`).
- Génération de tests d'acceptation Gherkin (ATDD) depuis la user story.
- Tests non fonctionnels : outil `run_load_smoke` (latence p95 de l'API FastAPI sous charge légère).
- Tableau de bord Streamlit lisant `logs/trace.jsonl` : chaîne d'outils visualisée par scénario.
