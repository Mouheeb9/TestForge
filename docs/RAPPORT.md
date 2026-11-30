# TestForge MCP — un serveur MCP « atelier de test » piloté par des agents IA

_Rapport de projet — module Vérification et test logiciel, ENISO IA-3, 2026-2027._

## 1. Contexte et problématique

Le test représente une part majeure de l'effort de développement (de l'ordre de 30 %, jusqu'à 50 % pour les
logiciels critiques, chiffres du chapitre 1). Les assistants à base de LLM savent produire des tests, mais un
simple « écris des tests pour ce code » souffre de défauts connus : oracles tirés du code (donc des bugs), tests
répétitifs (paradoxe du pesticide), aucune mesure de leur efficacité, aucune traçabilité vers les exigences et
aucune décision de sortie argumentée.

**Question :** donner à des agents LLM l'outillage et le *processus* d'un testeur — exposés via le Model Context
Protocol (MCP) — améliore-t-il la qualité et la pertinence du test par rapport à un prompt unique ?

## 2. État de l'art (bref)

- **MCP** : protocole ouvert (JSON-RPC sur stdio/HTTP) par lequel un client LLM découvre des *tools*,
  *resources* et *prompts* exposés par un serveur. La qualité des descriptions d'outils conditionne le routage.
- **LLM et génération de tests** : bonne couverture syntaxique, oracles fragiles ; les approches récentes
  ajoutent exécution et rétroaction (boucles génération → exécution → correction).
- **Test de mutation** : injecte des fautes artificielles (opérateurs relationnels, arithmétiques, constantes)
  pour estimer la capacité de détection d'une suite ; les mutants survivants indiquent des tests manquants.

## 3. Conception

### 3.1 Architecture

Un **serveur MCP** (`server/`, SDK officiel `mcp`, transport stdio) expose 21 outils **déterministes** (aucun
appel LLM côté serveur, pour la reproductibilité), 9 resources et 3 prompts. Un **client** (`client/`) héberge
5 agents et une boucle tool-use manuelle sur l'API Messages (ou un LLM local via Ollama, ou une politique
déterministe hors-ligne). Le **SUT** est un service de paie avec ses exigences et une vérité terrain de 12 bugs.

### 3.2 Processus ISTQB → outils

| Activité du cours | Outils | Produit d'activité |
|---|---|---|
| Planification | `assess_risk`, `describe_sut` | `test_plan.md` |
| Analyse | `check_requirement_quality`, `extract_test_conditions` | `requirement_quality.json`, `test_conditions.json` |
| Conception | `generate_boundary_values`, `generate_equivalence_classes`, `generate_decision_table`, `generate_pairwise`, `generate_property_tests` | cas de test |
| Implémentation | `write_test_suite` | `tests/test_*.py` tracés `@pytest.mark.req` |
| Exécution | `run_tests`, `run_coverage`, `run_regression`, `confirm_fix`, `triage_failure` | journaux, `defects.json` |
| Évaluation des critères de sortie | `mutation_score`, `traceability_matrix`, `exit_criteria_check` | `traceability.md`, `exit_criteria.json` |
| Clôture | `root_cause_5whys`, `generate_report` | `rca/*.json`, `test_summary_report.md` |

L'orchestrateur est une machine à états Planner → Analyst → Designer → Runner → Critic dont le chemin dépend
de la *route* choisie par le Planner (nouvelle story, correctif, « tests verts », priorités, livraison, échec,
cycle complet).

### 3.3 Les 7 principes → mécanismes

| Principe | Mécanisme |
|---|---|
| 1. Présence, pas absence | `generate_report` refuse toute phrase du type « le logiciel est correct » (garde-fou testé) et chiffre le risque résiduel |
| 2. Exhaustivité impossible | `assess_risk` répartit un budget de tests ; pairwise et partitions réduisent les combinaisons |
| 3. Tester tôt | `check_requirement_quality` bloque la route « nouvelle story » si la story est ambiguë |
| 4. Regroupement des défauts | hotspots = complexité cyclomatique × churn git × criticité × part de commits « fix » |
| 5. Paradoxe du pesticide | boucle Critic → Designer guidée par les mutants survivants et les exigences non couvertes |
| 6. Dépendance au contexte | profils `low` / `standard` / `critical` : techniques suggérées et seuils de sortie |
| 7. Illusion de l'absence d'erreurs | les exigences ambiguës (REQ-014, REQ-015, US-001) restent signalées dans le rapport même si tout passe |

### 3.4 Chaîne erreur → défaut → défaillance → effet

Le modèle `Defect` porte `error_origin`, `fault_location`, `failure_observed`, `effect`. `triage_failure`
enregistre la défaillance (le test rouge) sans localiser le défaut (tester ≠ déboguer) ; `root_cause_5whys`
valide une analyse en 5 niveaux et complète la chaîne, comme l'exemple « salaires incorrects » du cours.

## 4. Implémentation

- **SUT** : `reference/` saine ; `v1_buggy/` **générée** depuis `bugs.yaml` (extraits `fixed`/`buggy`, lignes
  vérifiées) ; suite dorée de 52 tests qui passe sur la référence et tue chacun des 12 bugs ; `work/` = dépôt git
  à historique synthétique (≈ 80 % des commits sur `hours.py` et `tax.py`), `apply_fix.py DEF-n` y commite un
  correctif.
- **Exécution** : pytest en sous-processus (timeout, `pytest-json-report`) ; un plugin ajoute les `req_ids` au
  rapport JSON (traçabilité) ; `stdin=DEVNULL` indispensable sous Windows pour ne pas bloquer le canal MCP.
- **Mutateur AST maison** : ROR, AOR, LCR, constantes ±1, `return None` ; le mutant remplace seulement le segment
  source du nœud (diff d'une ligne) ; échantillon seedé, exécution parallèle ; un mutant n'est tué que par un test
  vert sur la cible non mutée.
- **Régression** : `git diff` → modules modifiés → fermeture du graphe d'imports → tests impactés ; comparaison
  avec `base_ref` (extrait par `git archive`) pour distinguer régression et échec préexistant.
- **Garde-fous** : les agents ne voient que leurs outils (filtrage client) ; aucun outil n'écrit dans `sut/`
  (suites dans `sut/` et cible « référence » refusées) ; budget global d'appels ; journal `logs/trace.jsonl`
  (agent, outil, arguments, durée) ; noms de fichiers assainis (traversée de chemin neutralisée, testée).
- **Qualité** : 74 tests du projet, `ruff`, CI GitHub Actions ; décisions dans `docs/DECISIONS.md`.

## 5. Protocole d'évaluation et résultats

**Protocole.** 13 besoins (`eval/scenarios.yaml`), chacun avec un ensemble d'outils attendus, un ensemble
d'outils acceptables et un critère de réussite. Métriques : route correcte, **précision du routage** (appels
attendus ou acceptables / appels), **rappel** (outils attendus appelés / attendus), réussite, appels, tokens,
coût. Pour les scénarios qui produisent une suite, celle-ci est rejouée contre la vérité terrain : bugs
injectés détectés (sur 12, chaque bug isolé dans sa propre variante), faux positifs (tests rouges sur la
référence saine), score de mutation **sur la référence**, couverture des exigences. Baseline : un seul prompt
« écris des tests pytest » recevant le code et les exigences. Trois répétitions (graine différente).
Ablations : (a) sans boucle anti-pesticide, (b) sans `assess_risk`, (c) descriptions MCP minimales.

**Résultats.** Voir `docs/eval_results.md` (tableaux complets et figures). Synthèse :

| Système (scénario full_cycle) | n | Bugs détectés /12 | Faux positifs | Mutation (réf.) | Exigences couvertes |
|---|---|---|---|---|---|
| Agents + MCP, politique scripted (boucle anti-pesticide) | 3 | 12 | 0 | 87,5 % | 81,2 % |
| Ablation (a) : sans boucle anti-pesticide | 1 | 6 | 0 | 60,0 % | — |
| Agents + MCP, LLM local Ollama llama3.2 (3 B) | 1 | 0 | 0 | 0 % | 0 % |
| Baseline « un seul prompt », Ollama llama3.2 | 1 | 0 | 13 | 5,0 % | 100 % (marqueurs seulement) |

- **Routage (scripted, 13 scénarios × 3)** : route correcte 100 %, précision 1,00, rappel 1,00, réussite 100 %.
  Attendu par construction (choix d'outils codés) : ces chiffres valident le harnais et les outils, pas un LLM.
- **Principe 5 mesuré** : retirer la boucle mutation → tests ciblés divise par deux les bugs détectés (12 → 6) et
  fait chuter le score de mutation de 87,5 % à 60 %.
- **LLM local (Ollama llama3.2, 3 B), 13 scénarios × 1 (+ 2 exécutions d'un premier passage interrompu, 15 au
  total)** : route correcte 87 %, mais précision 0,53 et rappel 0,17, réussite 13 % (seuls `where` et
  `where_budget`, qui ne demandent qu'un outil, réussissent). Le petit modèle choisit en général un seul outil
  puis s'arrête (1,3 appel par scénario) ; il appelle `describe_sut` au lieu de `check_requirement_quality` sur la
  story ambiguë et n'écrit aucune suite sur `full_cycle` (0/12).
- **Baseline « un seul prompt » (llama3.2)** : 16 tests syntaxiquement valides et tous tracés vers une exigence
  (d'où 100 % de « couverture » des exigences, au sens des marqueurs seulement), mais **13 faux positifs** sur la
  référence saine (oracles faux), 0/12 bug détecté et 5 % de mutation : sans exécution ni rétroaction, le modèle
  écrit des assertions qu'il ne vérifie pas.
- **Lecture** : avec un modèle de 3 B, ni les agents + MCP ni le prompt unique ne produisent une suite utile ;
  l'écart se joue sur la capacité à enchaîner les outils, que le backend scripted montre atteignable (12/12).
  L'évaluation se limite volontairement à un modèle local gratuit (aucune API payante) ; un modèle plus grand
  n'a pas été évalué.

## 6. Discussion

- **Ce que montrent les résultats** : voir la synthèse ci-dessus ; l'apport principal du MCP n'est pas de
  « mieux écrire » un test mais de rendre la démarche mesurable (mutation, traçabilité, critères de sortie) et
  de faire évoluer la suite (principe 5).
- **Limites** : SUT petit et synthétique ; heuristiques lexicales d'ambiguïté ; le backend *scripted* est une
  politique codée (référence haute, pas un résultat de LLM) ; l'évaluation LLM a été faite avec un petit modèle
  local gratuit (llama3.2, 3 B), ce qui sous-estime vraisemblablement un modèle de pointe ; le score de
  mutation sur la cible buggée est plafonné par les tests déjà rouges.
- **Menaces à la validité** : bugs injectés par l'auteur (biais de construction) ; ensembles d'outils « attendus »
  définis par l'auteur ; oracle de la politique scripted écrit à partir des mêmes exigences que la référence ;
  faible nombre de répétitions.

## 7. Conclusion et perspectives

TestForge montre qu'un serveur MCP calqué sur le processus de test du cours permet à des agents de planifier
selon le risque, de refuser de tester une exigence ambiguë, de concevoir avec des techniques boîte noire, de
trier les échecs, de mesurer l'efficacité de leurs tests et de décider de la sortie de façon argumentée.
Perspectives : autres langages (adapter `runner` et le mutateur), intégration CI (un commentaire de PR par
`exit_criteria_check`), composition avec d'autres serveurs MCP (GitHub, filesystem), tests d'acceptation Gherkin
(ATDD), tests non fonctionnels (latence de l'API), tableau de bord des traces.
