---
marp: true
title: TestForge MCP — soutenance
paginate: true
---

# TestForge MCP
## Un atelier de test MCP piloté par des agents IA

Module Vérification et test logiciel — ENISO IA-3 — 2026-2027

---

## Problème

- Le test coûte 30 % à 50 % de l'effort (logiciels critiques) — chapitre 1
- Un LLM « écris-moi des tests » : tests répétitifs, oracles douteux, aucune mesure de leur efficacité
- Idée : donner aux agents **les outils et le processus du testeur**, pas seulement un prompt

---

## Architecture

- **Serveur MCP** (21 outils déterministes, resources, prompts) organisé selon le processus ISTQB
- **Client** : 5 agents (Planner, Analyst, Designer, Runner, Critic indépendant), boucle tool-use, budget, traces
- **SUT** : service de paie + 15 exigences + 12 bugs injectés (vérité terrain)

---

## Le processus du cours → les outils

| Activité | Outils |
|---|---|
| Planification | assess_risk |
| Analyse | check_requirement_quality, extract_test_conditions |
| Conception | limites, équivalence, table de décision, pairwise, propriétés |
| Implémentation / exécution | write_test_suite, run_tests, run_coverage, run_regression, confirm_fix, triage_failure |
| Évaluation / clôture | mutation_score, traceability_matrix, exit_criteria_check, root_cause_5whys, generate_report |

---

## Les 7 principes → 7 mécanismes

1. Rapport : jamais « correct », toujours un risque résiduel
2. & 4. Hotspots : complexité × churn × criticité, budget Pareto
3. Test statique de la user story avant le code
5. Boucle mutation → tests ciblés sur les survivants
6. Profils de criticité → seuils de sortie
7. Exigences ambiguës signalées même si 100 % des tests passent

---

## Démo 1 — « Voici la user story du calcul de salaire »

- `check_requirement_quality` : score 0/100, termes vagues (« correctement », « comme il faut »), pas de critère
  d'acceptation, incohérence semaine/mois
- L'agent **s'arrête** et liste les questions au Product Owner (principe 3)
- Story clarifiée → conditions → partitions + table de décision → suite pytest tracée

---

## Démo 2 — « Mes tests passent à 100 %, je livre ? »

- Le développeur arrive avec sa suite : 22 tests, tous verts
- `mutation_score` : 37,5 % seulement → survivants (bornes, opérateurs)
- Critic → Designer : valeurs limites ciblées + exigences non couvertes
- Re-mesure : 62,5 % ; 24 nouveaux tests rouges = bugs que la suite laissait passer (60 h, 2 ans, 10 ans…)

---

## Démo 3 — « J'ai corrigé DEF-3 »

- `confirm_fix` : tests de REQ-004 verts → confirmé
- `run_regression` : seuls les tests impactés par le `git diff`, comparés à `base_ref`
  → « aucune régression (échecs préexistants déjà rouges) »
- Décision toujours NO-GO : il reste 11 bugs, c'est la bonne réponse

---

## Démo 4 — « Version 1.1, on livre vendredi ? »

- Tous les correctifs livrés → `confirm_fix` sur chaque défaut encore ouvert (TF-001, TF-002 : confirmés)
- 88 tests verts, 0 rouge ; couverture lignes 97 % ; mutation 87,5 % ; exigences couvertes 81 %
- **GO**, avec risque résiduel : REQ-014, REQ-015, US-001 ambiguës donc non testées (principe 7)

---

## Évaluation

- 13 scénarios, 3 répétitions, précision / rappel du routage
- Qualité des suites contre la vérité terrain : bugs détectés /12, faux positifs, mutation sur la référence, REQ couvertes
- Baseline 1 prompt vs agents + MCP ; ablations : sans boucle anti-pesticide, sans assess_risk, descriptions minimales

Résultats : `docs/eval_results.md`

---

## Limites et perspectives

- SUT petit ; heuristiques d'ambiguïté ; évaluation LLM avec un petit modèle local gratuit (llama3.2, 3 B)
- Perspectives : autres langages, intégration CI, composition avec d'autres serveurs MCP (GitHub, filesystem),
  tests d'acceptation Gherkin, tableau de bord des traces
