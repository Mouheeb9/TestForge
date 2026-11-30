# Journal des décisions

| # | Décision | Raison |
|---|---|---|
| D1 | `mcp>=1.2,<2` épinglé | Le SDK `mcp` 2.x a renommé `FastMCP` en `MCPServer` ; le document de projet cible l'API `FastMCP` (1.x), stable et documentée. |
| D2 | `uv` comme gestionnaire d'environnement | Disponible sur la machine, rapide, lockfile reproductible. |
| D3 | `Makefile` + `tasks.py` équivalent | `make` n'est pas installé sous Windows ; `uv run python tasks.py demo` fait la même chose. |
| D4 | Le serveur log en `WARNING` | Évite de polluer stderr à chaque requête MCP. |
| D5 | SUT découpé en modules (`hours`, `bonus`, `tax`, `money`, `payslip`, `api`) + façade `calc.py` | Donne du grain à `assess_risk` (churn par fichier) et à `run_regression` (tests impactés par module). |
| D6 | `v1_buggy/` est **générée** depuis `reference/` par `build_buggy.py` à partir de `bugs.yaml` (extraits `fixed`/`buggy`) | Garantit la cohérence vérité terrain ↔ code ; les lignes de `bugs.yaml` sont vérifiées automatiquement. |
| D7 | `sut/work/` = copie git de `v1_buggy` avec historique synthétique (40 commits, ~80 % sur `hours.py`/`tax.py`) ; `apply_fix.py DEF-n` y commite le correctif | Un seul dépôt sert à la fois au churn (`assess_risk`), au `git diff` (`run_regression`) et au test de confirmation. Les commits synthétiques ne touchent qu'une ligne `# rev N` en fin de fichier. |
| D8 | Cible par défaut des outils : `TF_TARGET`, sinon `sut/work` s'il existe, sinon `sut/v1_buggy` | Les corrections simulées sont visibles sans configuration. |
| D9 | Paie **hebdomadaire** (40 h / 48 h / 60 h, barème hebdomadaire) | Cohérent avec les seuils d'heures du document ; la user story US-001 parle « du mois » : ambiguïté volontaire. |
| D10 | Outils d'exécution : cible limitée à `work`/`v1_buggy` ; suites dans `sut/` refusées | La référence saine et la suite dorée sont la vérité terrain : y donner accès aux agents fausserait l'évaluation. `TF_TARGET` (variable d'environnement) reste utilisable par l'évaluation. |
| D11 | `sut/defect_reports.yaml` = bug tracker (symptôme + REQ, sans localisation) lu par `confirm_fix` | Le scénario « j'ai corrigé DEF-3 » suppose un ticket existant. Les défauts trouvés par les agents reçoivent des ids `TF-xxx`. |
| D12 | `run_regression` compare les tests impactés entre `base_ref` (extrait via `git archive`) et `head_ref` | Distingue vraie régression (vert → rouge) et échec préexistant (rouge des deux côtés). |
| D13 | Sous-processus lancés avec `stdin=DEVNULL` | Sous Windows, un enfant qui hérite du stdin MCP du serveur bloque jusqu'au timeout. |
| D14 | Plugin pytest `server.pytest_plugin` : marqueur `req` + `req_ids` dans les métadonnées du rapport JSON | Traçabilité test → exigence sans dépendre d'un conftest dans la suite. |
| D15 | Mutant tué = un test VERT sur la cible non mutée devient rouge ; `-x` seulement si la base est 100 % verte | Sur le SUT buggé, des tests sont déjà rouges : ils ne doivent ni tuer ni masquer de mutants. |
| D16 | Profil `standard` : ajoute « 0 test en échec », « 0 défaut critique ouvert », « ≥ 80 % des exigences couvertes » aux seuils du document | Sans cela, un SUT à 12 bugs connus pourrait obtenir GO sur la seule couverture. |
| D17 | Le mutant remplace uniquement le segment source du nœud (positions AST) au lieu de `ast.unparse` du module | Conserve la mise en forme : diff d'une ligne, lisible dans le rapport. |
| D18 | `check_requirement_quality` : mode heuristique seul côté serveur ; la reformulation est laissée à l'agent | Outils déterministes (règle du projet). Le mode LLM optionnel n'est pas implémenté dans `server/`. |
| D19 | Outil supplémentaire `describe_sut` (API publique : signatures + docstrings, sans le corps) | Les agents doivent connaître les cibles `module.fonction` pour écrire des cas, tout en restant en boîte noire. |
| D20 | Criticité d'un module = criticité max des `REQ-xxx` cités dans son code source | Lien automatique code ↔ exigences sans fichier de mapping manuel. |
| D21 | Boucle tool-use **manuelle** sur l'API Messages (pas le Tool Runner) | Les outils sont des appels MCP asynchrones, filtrés par agent, soumis à un budget global et journalisés ; la même boucle sert aux backends Ollama et scripted. |
| D22 | Modèle par défaut `claude-opus-5-5` (`TF_MODEL`), thinking adaptatif, effort `medium` (`TF_EFFORT`), repli serveur en cas de refus (`fallbacks: "default"`) | Modèle courant recommandé ; le contenu complet de la réponse (blocs thinking compris) est réinjecté tel quel. |
| D23 | Trois backends LLM : `anthropic`, `ollama` (local, llama3.2) et `scripted` (testeur expert déterministe) ; `auto` = anthropic si une clé est présente, sinon scripted | Pas de clé API sur la machine de développement : la démo et les tests d'intégration doivent tourner hors-ligne et de façon reproductible. Le mode scripted N'EST PAS un LLM (choix d'outils codés) ; il est présenté comme tel dans l'évaluation. |
| D24 | Le Critic reçoit aussi `root_cause_5whys` et `generate_report` (clôture) | Le tableau des agents ne place pas les outils de clôture ; le Critic, indépendant, est le mieux placé. |
| D25 | Boucle anti-pesticide : Critic (revue de traçabilité) → Designer (survivants + exigences non couvertes) → Runner (re-mesure), 3 tours max, arrêt si seuil atteint ou stagnation | « Le Critic relance le Designer » ; la stagnation évite de brûler le budget. Pour « mes tests passent », la cible est le seuil du profil critique (80 %). |
| D26 | Le score de mutation est mesuré sur la cible buggée (`sut/work`) | Seuls les tests verts comptent (D15) ; les mutants dont seul un test déjà rouge serait tueur survivent, ce qui plafonne le score : limite documentée. |
| D27 | Pas de GIF de démo ; transcription texte de `tasks.py demo` dans `docs/demo_transcript.txt` | Capture d'écran animée non automatisable ici ; la transcription est reproductible. |
| D28 | Évaluation LLM avec Ollama `llama3.2` (local), température 0.2, graine = n° de répétition | Pas de clé API disponible ; une petite variance est nécessaire pour que N = 3 ait un sens. |
| D29 | Baseline : le modèle reçoit le **code** et les exigences, et doit tagger `@pytest.mark.req` | Cas d'usage typique « écris des tests pour ce code » ; le tag rend la couverture des exigences comparable. |
| D30 | Scénario de démo 4 « version 1.1, je livre ? » : `apply_fix.py ALL` corrige les 12 bugs, la route `release` fait d'abord `confirm_fix` sur chaque défaut encore ouvert | Sans lui, la démo ne montre jamais de GO. Un GO n'a de sens que sur une version corrigée : sur la version buggée, NO-GO est la bonne réponse. Confirmer les défauts ouverts avant de livrer est l'usage ISTQB. |
| D31 | `write_test_suite` accepte des cas « API HTTP » (`target = module.app`, `inputs = {method, path, json}`, attendu = code HTTP ou champ JSON) ; le Designer scripté couvre REQ-013 lors de la boucle | REQ-013 (API) n'était jamais testée : la couverture des exigences plafonnait à 75 % (< 80 % du profil standard). |
