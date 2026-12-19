# Journal de bord — AskData

Suivi chronologique court : **une entrée par tâche terminée**, la plus récente en bas.
L'explication technique complète de chaque partie est dans `documentation/`.

## Modèle d'entrée

```
## [AAAA-MM-JJ] Titre de l'étape
- Auteur : Hakim | Achraf
- Chapitre du rapport : ChX
- Documentation : documentation/NN_*.md
- Réalisé :
- Décisions et justification :
- Problèmes rencontrés et solutions :
- Résultats / chiffres :
- Captures à faire :
```

---

## [2026-11-15] Phase 0 — Initialisation du projet
- Auteur : Hakim
- Chapitre du rapport : Ch1, Ch3, Ch4, Ch5.1
- Documentation : documentation/00_initialisation.md
- Réalisé : structure du dépôt ; environnement uv Python 3.11.17 (principal + dev installés, groupe `train` verrouillé mais non installé) ; `scripts/check_env.py` ; Docker Compose PostgreSQL 16 + pgvector avec healthcheck ; rôles `askdata_admin` / `askdata_reader` ; chargement d'AdventureWorks ; téléchargement de BIRD mini-dev ; procédure manuelle Spider / BIRD dev ; PLAN_RAPPORT.md, documentation ; premier commit Git.
- Décisions et justification : uv (lockfile universel, rapidité) ; image pgvector/pgvector:pg16 (pas de base vectorielle séparée) ; rôle lecteur avec double barrière (transaction read-only + absence de privilèges) car le SQL est écrit par un LLM ; Ruby exécuté dans un conteneur éphémère ; port PostgreSQL lié à 127.0.0.1.
- Problèmes rencontrés et solutions : Docker Desktop non démarré (lancé) ; `uv venv --python 3.11` échoue 2 fois sur un lien de version Windows (venv créé en pointant l'interpréteur 3.11.17 directement) ; BIRD mini-dev 801 Mo > 500 Mo (accord demandé) ; BOM UTF-8 dans `.env` (retiré, lecture `utf-8-sig`) ; mot de passe affiché dans les logs du script de chargement (masqué).
- Résultats / chiffres : 234 paquets verrouillés ; 19/19 imports OK ; conteneur `healthy` ; AdventureWorks 68 tables, 31 465 commandes, 121 317 lignes de commande, 110 MB ; SELECT OK et CREATE TABLE / UPDATE / DELETE refusés pour `askdata_reader`.
- Captures à faire : check_env ; docker compose ps (healthy) ; fin du chargement AdventureWorks ; tests du rôle lecteur (2 barrières) ; arborescence ; dossier BIRD mini-dev.

## [2026-11-16] Phase 0 — Jeux de données complétés et nettoyés
- Auteur : Hakim
- Chapitre du rapport : Ch4, Ch6
- Documentation : documentation/00_initialisation.md (sections 4.6, 4.7, 8, 9, 10)
- Réalisé : téléchargement manuel de Spider 1.0 et BIRD dev ; correction de la structure (bases BIRD dev remontées d'un niveau, `__MACOSX` / `.DS_Store` supprimés) ; retéléchargement de BIRD mini-dev (versions SQLite / MySQL / PostgreSQL) ; ménage (`minidev.zip`, `adventureworks/build/`, image `ruby:3.3-slim`) ; `check_manual_datasets.py` réécrit avec contrôles réels (nombre de questions, bases au bon niveau) ; reprise de téléchargement dans `_common.download()` ; dépôt déplacé de `AskData/askdata/` vers `AskData/`.
- Décisions et justification : jeu de test Spider conservé (seule évaluation sur bases jamais vues) ; bases SQLite de mini-dev supprimées seulement si identiques octet par octet à BIRD dev — elles ne l'étaient pas, donc conservées.
- Problèmes rencontrés et solutions : noms de fichiers Spider avec `:` refusés par Windows (ignorés) ; téléchargement interrompu à 672 Mo (reprise HTTP Range) ; collision de casse Windows `minidev/MINIDEV` vs `minidev/minidev` (renommage préalable) ; ancien contrôle « dossier non vide » n'avait pas vu le niveau en double.
- Résultats / chiffres : 13/13 contrôles OK ; Spider 7 000 train / 1 034 dev / 166 bases ; BIRD dev 1 534 questions / 11 bases ; mini-dev 500 questions × 3 dialectes + dumps PostgreSQL (1 001,9 Mo) et MySQL (1 042,5 Mo) ; 5 bases sur 11 différentes entre mini-dev et BIRD dev (ex. toxicology.atom 9 111 vs 12 333 lignes) ; `data/raw/` = 6,5 Go.
- Captures à faire : sortie de `check_manual_datasets.py` ; tableau mini-dev vs BIRD dev.

## [2026-11-25] Phase 1 — Baseline Text-to-SQL de bout en bout
- Auteur : Hakim
- Chapitre du rapport : Ch3, Ch4, Ch5.2, Ch5.3, Ch5.4, Ch6
- Documentation : documentation/01_baseline.md
- Réalisé : modèle `qwen2.5-coder:7b` installé dans Ollama, appelé via litellm (config dans `.env`) ; `src/askdata/db/` (connexion `askdata_reader`, extraction du schéma depuis `pg_catalog` rendue en texte compact, exécution lecture seule avec `statement_timeout` 30 s et limite de lignes) ; validateur sqlglot (une seule instruction, SELECT/WITH seuls, fonctions dangereuses refusées, LIMIT ajouté) ; agent baseline (question + schéma complet → LLM → extraction → validation → exécution → résultat pydantic), prompt versionné `baseline_v1`, CLI `python -m askdata.agent` ; interface Streamlit ; base `bird_minidev` chargée (11 schémas, droits SELECT au lecteur) ; `eval/run_bird.py` (EX ensembliste, par difficulté, JSONL, MLflow) ; 46 tests pytest.
- Décisions et justification : schéma du seul `db_id` + evidence dans le prompt (protocole BIRD standard) ; comparaison ensembliste avec arrondi à 4 décimales ; `--row-limit 100000` en évaluation (13 requêtes de référence dépassent 1 000 lignes) ; un schéma PostgreSQL par base BIRD pour isoler les bases et garder les noms d'origine ; store MLflow SQLite (le store fichiers est refusé par MLflow 3.18) ; connexion forcée en 127.0.0.1.
- Problèmes rencontrés et solutions : port 5432 occupé par un autre conteneur (libéré par l'utilisateur) ; connexions de 11 s via `localhost`/IPv6 (127.0.0.1 forcé) ; domaines AdventureWorks affichés à la place des types (résolution via `pg_type`) ; lignes `OWNER TO xiaolongli` du dump (filtrées) ; erreur CUDA ponctuelle d'Ollama au premier appel (non reproduite) ; MLflow refusant `./mlruns` (SQLite) ; Streamlit exposé sur 0.0.0.0 et port 8501 pris (`.streamlit/config.toml`, port 8502).
- Résultats / chiffres : BIRD mini-dev 500 questions : **EX 42,8 %** (simple 58,8 %, moderate 38,8 %, challenging 29,4 %), SQL valide 81,2 %, validateur 99,6 %, 92 erreurs d'exécution (dont 47 colonnes inexistantes), latence médiane 9,1 s / p95 22,7 s, 92 min, run MLflow `d85f979dac3b40448f5ef928d10164c5` ; meilleure base superhero 73,1 %, pire financial 12,5 % ; requêtes de référence 500/500 exécutables ; chargement BIRD 75 tables / 3 898 114 lignes en 215 s ; CLI AdventureWorks « 5 produits les plus vendus » correcte en 58,5 s ; 46 tests OK, ruff OK.
- Captures à faire : ch5_cli_baseline ; ch5_streamlit_baseline ; ch5_streamlit_erreur ; ch3_validateur_refus ; ch4_bird_chargement ; ch6_bird_run_complet ; ch6_mlflow_runs ; ch6_mlflow_run_detail.

## [2026-12-05] Phase 2a — Analyse des erreurs de la baseline
- Auteur : Hakim
- Chapitre du rapport : Ch6
- Documentation : documentation/02_analyse-erreurs.md
- Réalisé : script `eval/analyze_errors.py` (classement automatique des échecs techniques par message d'erreur et des erreurs de sens par forme du résultat, indicateurs tables / littéraux, plafond, export d'échantillon) ; annotation manuelle de 30 erreurs de sens (graine 0).
- Décisions et justification : classement automatique + échantillon annoté (l'automatique ne voit que la forme, l'annotation donne la cause) ; ordre de la phase 2 fixé d'après les chiffres : auto-correction et prompt v2, puis descriptions/valeurs de colonnes, exemples dynamiques, sélection du schéma.
- Problèmes rencontrés et solutions : nom du fichier de sortie tronqué au point de `qwen2.5` (construit depuis `stem`).
- Résultats / chiffres : 94 échecs techniques (47 colonnes inexistantes, 21 fonctions/opérateurs, 8 GROUP BY) ; 192 erreurs de sens (93 valeurs différentes, 36 résultats vides, 27 nombres de lignes, 30 colonnes en trop, 6 manquantes) ; plafond « colonnes demandées seulement » +15 réponses (+3 points) ; annotation : jointures 9/30, indice ignoré 6/30, colonnes en trop 5/30, référence discutable (tri des NULL) 3/30.
- Captures à faire : ch6_analyse_erreurs.

## [2026-12-05] Phase 2b — Agent v2 : auto-correction et prompt v2
- Auteur : Hakim
- Chapitre du rapport : Ch3, Ch5.2, Ch6
- Documentation : documentation/03_agent-v2-auto-correction.md
- Réalisé : `GraphAgent` (graphe LangGraph generate → validate → execute → record → repair, 3 générations max, trace par tentative) ; `tools/error_hints.py` (pistes de correction : colonnes/tables proches, 12 fonctions SQLite/MySQL traduites, NULLIF, GROUP BY, CAST, LIMIT a,b) ; prompts `agent_v2` et `repair_v1` ; `agent/factory.py` ; CLI `--agent/--max-attempts` ; Streamlit sur l'agent v2 avec panneau des tentatives ; `run_bird.py --agent graph --max-attempts N` + métriques de correction ; 15 tests.
- Décisions et justification : correction après exécution à partir du message PostgreSQL (aucun faux positif) ; conversation qui s'allonge ; 3 générations (cahier des charges) ; pas de relance sur résultat vide ; baseline inchangée pour rester reproductible ; `--max-attempts 1` pour isoler l'effet du prompt.
- Problèmes rencontrés et solutions : section system obligatoire dans le chargeur de prompts (rendue facultative) ; tests sans LLM ni base (dépendances injectables).
- Résultats / chiffres : 53 tests OK hors base, ruff OK ; scores BIRD à mesurer (runs a1 et a3).
- Captures à faire : ch5_streamlit_autocorrection ; ch5_cli_autocorrection ; ch6_bird_v2_a1 ; ch6_bird_v2_a3.

## [2026-12-05] Jeu d'évaluation multilingue FR / EN / darija
- Auteur : Achraf
- Chapitre du rapport : Ch4, Ch6
- Documentation : documentation/04_jeu-evaluation-multilingue.md
- Réalisé : 150 questions sur AdventureWorks × 4 versions (fr, en, darija arabe, darija latin) avec une requête de référence commune ; chaque requête exécutée et contrôlée (validateur, erreurs, résultat non vide, ex aequo) ; `eval/check_eval_set.py` ; `eval/run_askdata.py` (EX par langue et par difficulté, MLflow `askdata-multilingue`) ; mots réservés entre guillemets dans le schéma rendu.
- Décisions et justification : fichier JSON unique (parallélisme garanti) au lieu d'un dossier par langue ; nombre de lignes attendu stocké pour détecter une base différente ; darija dans les deux écritures (usage réel).
- Problèmes rencontrés et solutions : 4 questions au résultat toujours nul remplacées ; 3 questions avec ex aequo reformulées ; colonne `group` non guillemetée dans le schéma (corrigé).
- Résultats / chiffres : 150 questions (47 simples, 65 moyennes, 38 difficiles ; 12 domaines) ; 150/150 requêtes valides et exécutables ; scores par langue à mesurer.
- Captures à faire : ch4_jeu_multilingue_exemple ; ch4_check_eval_set ; ch6_scores_par_langue.

## [2026-12-05] Phase 2c — Schéma enrichi (descriptions et valeurs des colonnes)
- Auteur : Hakim
- Chapitre du rapport : Ch3, Ch5.2, Ch6
- Documentation : documentation/05_schema-enrichi.md
- Réalisé : `db/enrichment.py` (commentaires PostgreSQL utiles, descriptions BIRD, valeurs réelles) ; `render_schema(annotate=True)` ; prompt `agent_v3` ; option `--enrich` (CLI, run_bird, run_askdata) ; Streamlit sur schéma enrichi ; 3 tests.
- Décisions et justification : filtres de pertinence (codages, formules ; catégories ≤ 10 valeurs ; exemples seulement pour les colonnes « nom ») pour tenir dans 16 384 tokens ; échantillon de 50 000 lignes ; prompt v3 séparé pour garder v2 reproductible.
- Problèmes rencontrés et solutions : prompt × 2,6 au premier essai (filtres → +45 %) ; CSV BIRD avec BOM et encodages variables.
- Résultats / chiffres : AdventureWorks 32 commentaires gardés / 359, 65 colonnes avec valeurs, 0,49 s, 26 308 caractères (18 138 sans) ; BIRD 610 / 799 colonnes décrites ; 60 tests OK hors base ; scores à mesurer.
- Captures à faire : ch5_prompt_enrichi.

## [2026-12-10] Évaluation BIRD de l'agent v2 (1 et 3 essais)
- Auteur : Hakim
- Chapitre du rapport : Ch6
- Documentation : documentation/03_agent-v2-auto-correction.md (section 8)
- Réalisé : runs BIRD mini-dev `--max-attempts 1` et `--max-attempts 3` (500 questions chacun), analyse d'erreurs du run à 3 essais, comparaison question par question avec la baseline ; correction du comparateur de résultats pour les colonnes tableau (`ARRAY_AGG`).
- Décisions et justification : run à 1 essai pour isoler l'effet du prompt de celui de la boucle (première tentative identique sur 495/500 questions grâce à la température 0) ; reprise par `--resume` après interruption plutôt que de tout relancer.
- Problèmes rencontrés et solutions : PostgreSQL injoignable au premier lancement (conteneur MaintiDoc sur le port 5432, arrêté) ; `TypeError: unhashable type: 'list'` à la question 231 (valeurs tableau converties en tuples) ; run interrompu par l'extinction du PC (reprise avec `--resume`).
- Résultats / chiffres : EX 42,8 % (baseline) → 43,8 % (prompt v2) → **47,4 %** (auto-correction) ; échecs techniques 94 → 32 ; 90 questions corrigées, 18 devenues justes, 0 perdue ; tentatives moyennes 1,26 ; latence médiane 9,4 s, p95 38,7 s ; `financial` 13,3 % → 23,3 %. Erreurs de sens 192 → 231 : la boucle répare la syntaxe, pas le sens.
- Captures à faire : ch6_bird_v2_a1 (résumé du run à 1 essai) ; ch6_bird_v2_a3 (résumé du run à 3 essais) ; ch6_mlflow_comparaison (les 3 runs côte à côte dans MLflow).

## [2026-12-10] Fine-tuning LoRA : préparation sur Colab
- Auteur : Achraf
- Chapitre du rapport : Ch5.5, Ch6
- Documentation : documentation/06_fine-tuning-lora-colab.md
- Réalisé : `training/prepare_dataset.py` (Spider train → conversations au format de l'agent, SQL converti en PostgreSQL) ; notebook `training/finetune_lora_colab.ipynb` (QLoRA 4 bits avec Unsloth, perte sur la réponse seule, export GGUF Q4_K_M) ; `training/Modelfile` pour Ollama ; `training/data/` et `training/outputs/` exclus de Git.
- Décisions et justification : entraînement sur Colab (GPU local de 4 Go insuffisant) ; Spider train seulement pour éviter toute fuite vers les jeux d'évaluation ; même modèle de base et même quantification que le modèle actuel pour une comparaison directe.
- Problèmes rencontrés et solutions : noms de paramètres TRL qui varient selon les versions (signalé dans le notebook) ; nom du GGUF exporté variable (copie sous un nom fixe).
- Résultats / chiffres : 8 659 questions converties, 0 écartée ; 8 227 exemples d'entraînement, 432 de validation ; conversation moyenne 2 781 caractères, maximum 8 201 (bien sous la limite de 4 096 tokens). Entraînement pas encore lancé.
- Captures à faire : ch5_colab_entrainement ; ch5_colab_export ; ch6_bird_finetune.

## [2026-12-10] Évaluation du schéma enrichi (BIRD) et du jeu multilingue (français, anglais)
- Auteur : Hakim (BIRD), Achraf (jeu multilingue)
- Chapitre du rapport : Ch6
- Documentation : documentation/05_schema-enrichi.md, documentation/04_jeu-evaluation-multilingue.md (sections 8)
- Réalisé : run BIRD mini-dev avec `--enrich` (agent v2, 3 essais, prompt v3) et analyse d'erreurs ; run du jeu multilingue en français et en anglais (150 questions × 2) ; comparaisons question par question, par base et par domaine.
- Décisions et justification : évaluation de la darija reportée (décision de l'équipe) pour avancer sur la sélection du schéma et les exemples dynamiques ; les 300 formulations restent dans le jeu.
- Problèmes rencontrés et solutions : run multilingue interrompu puis repris avec `--resume` (durée enregistrée partielle) ; recul de `california_schools` analysé (colonnes voisines rendues visibles par les descriptions).
- Résultats / chiffres : BIRD 47,4 % → **50,6 %** avec enrichissement (moderate 44,0 → 49,2 %, challenging 34,3 → 37,3 %) ; résultats vides 42 → 31 ; corrections réussies 18 → 27 ; ≈ 2 590 tokens par appel contre ≈ 910. Jeu multilingue : **français 60,0 %, anglais 66,0 %** (difficiles 23,7 % contre 39,5 %) ; 83 questions justes dans les deux langues, 44 fausses dans les deux ; ≈ 7 070 tokens par appel sur AdventureWorks.
- Captures à faire : ch6_bird_enrichi (résumé du run) ; ch6_scores_fr_en (résumé du run multilingue) ; ch6_mlflow_ablations (les runs BIRD côte à côte).

## [2026-12-11] Phase 2d — Exemples dynamiques (pgvector)
- Auteur : Hakim
- Chapitre du rapport : Ch2, Ch3, Ch5.2, Ch6
- Documentation : documentation/07_exemples-dynamiques.md
- Réalisé : package `rag/` (encodeur multilingue, conversion Spider, recherche pgvector) ; `scripts/build_example_bank.py` (base `askdata_rag`, table `examples`, index HNSW, droits lecteur, vérification) ; prompt `agent_v4` ; option `--examples` (CLI, run_bird, run_askdata) ; panneau « Exemples similaires » dans Streamlit ; 6 tests.
- Décisions et justification : banque Spider train uniquement (aucune fuite vers BIRD ni le jeu multilingue) ; similarité des questions avec `multilingual-e5-small` (multilingue, < 500 Mo) ; base dédiée pour ne pas polluer le schéma métier ; 3 exemples pour limiter la taille du prompt.
- Problèmes rencontrés et solutions : 2 848 requêtes Spider (33 %) avec des chaînes entre guillemets doubles, traduites en noms de colonnes PostgreSQL → conversion corrigée et jeu de fine-tuning regénéré ; création de l'extension réservée au super-utilisateur selon la version → repli sur `docker exec`.
- Résultats / chiffres : 8 604 exemples (55 doublons, 0 conversion impossible) ; chaîne complète vérifiée sur PostgreSQL 16 + pgvector avec un encodeur de test (recherche 1-2 ms, écriture refusée au lecteur) ; 66 tests OK, ruff OK ; scores BIRD et multilingue à mesurer.
- Captures à faire : ch5_build_example_bank ; ch5_streamlit_exemples ; ch6_bird_exemples.

## [2026-12-15] Phase 2e — Sélection du schéma
- Auteur : Hakim
- Chapitre du rapport : Ch2, Ch3, Ch5.2, Ch6
- Documentation : documentation/08_selection-schema.md
- Réalisé : `rag/schema_selector.py` (k tables les plus proches + tables ponts par plus court chemin FK, plafond 14, FK filtrées) ; commentaires des tables (`add_table_comments`) ; encodage « query » / « passage » ; option `--select-tables` (CLI, run_bird, run_askdata) et `SELECT_TABLES` (interface) ; `eval/eval_schema_selection.py` (rappel des tables sans LLM) ; encodeur sur le processeur par défaut ; 6 tests.
- Décisions et justification : similarité plutôt qu'un appel LLM (rapide, multilingue) ; tables ponts pour garder les jointures ; vecteurs des tables en mémoire (68 tables) ; pas de sélection sous 15 tables (BIRD) ; option désactivée par défaut jusqu'à la mesure.
- Problèmes rencontrés et solutions : plafond dépassable sans chemin FK (corrigé, test) ; carte graphique occupée par le LLM (encodeur sur CPU).
- Résultats / chiffres : 150 requêtes de référence = 1,5 table en moyenne (max 4) ; 68/68 tables commentées ; chaîne vérifiée avec un encodeur de test ; 72 tests OK ; rappel réel et score à mesurer.
- Captures à faire : ch5_selection_tables_streamlit ; ch6_rappel_selection.

## [2026-12-15] Phase 3a — Détection de langue et clarification
- Auteur : Hakim
- Chapitre du rapport : Ch3, Ch5.2, Ch6
- Documentation : documentation/09_langue-clarification.md
- Réalisé : `i18n.detect_language` (alphabet arabe, arabizi, mots-outils, langdetect en départage) ; prompt `agent_v5` (clarification + langue) ; statut `clarification`, champs `language` et `clarification` ; interface en v5 avec langue affichée et précision demandée ; `eval/eval_clarification.py` ; 10 tests.
- Décisions et justification : règles plutôt qu'une bibliothèque (la darija n'est reconnue par aucune) ; clarification dans le même appel LLM ; désactivée en évaluation pour garder des scores comparables ; nouveau prompt plutôt que modifier v4.
- Problèmes rencontrés et solutions : seuil de mots darija abaissé à 2 (une question manquée).
- Résultats / chiffres : détection 599/600 sur le jeu multilingue (fr 150, en 150, darija arabe 150, darija latin 149) — optimiste car liste écrite en connaissant le jeu ; 10/10 sur des phrases nouvelles ; 83 tests OK ; clarification à mesurer.
- Captures à faire : ch5_clarification_streamlit ; ch5_langue_detectee.

## [2026-12-15] Phase 2d — Mesure des exemples dynamiques (résultat négatif)
- Auteur : Hakim
- Chapitre du rapport : Ch6
- Documentation : documentation/07_exemples-dynamiques.md
- Réalisé : banque construite avec le vrai modèle (recherches de contrôle : anglais d=0,023, français d=0,107, darija d=0,217) ; BIRD mini-dev complet avec `--examples 3`.
- Décisions et justification : exemples désactivés par défaut (`N_EXAMPLES=0`) car aucun gain mesuré ; code et option conservés ; jeu multilingue non relancé (priorité à la darija).
- Problèmes rencontrés et solutions : exemples issus d'autres bases qui induisent le modèle en erreur (valeurs, tables) — documenté avec cas réels.
- Résultats / chiffres : BIRD 49,0 % contre 50,6 % (simple 58,1 %, moderate 48,8 %, challenging 36,3 %) ; 28 questions gagnées, 36 perdues ; +490 tokens et +1,8 s par question ; MLflow `eb36b2c1f0924489869e2e2438cecc2a`.
- Captures à faire : ch6_bird_exemples (MLflow, comparaison des deux runs).

## [2026-12-15] Phase 3b — Réponse complète (graphique et explication)
- Auteur : Hakim
- Chapitre du rapport : Ch3, Ch4, Ch5
- Documentation : documentation/10_reponse-complete.md
- Réalisé : `agent/answer.py` (suggest_chart, chart_data, explain, build_answer) ; prompt `answer_v1` ; interface : explication, chiffre clé, graphique Plotly ; CLI `--explain` ; option `EXPLAIN` ; 9 tests.
- Décisions et justification : graphique par règles (rapide, testable, sans LLM) ; explication par un 2e appel LLM avec phrase de repli ; étape après exécution, sans effet sur l'EX.
- Problèmes rencontrés et solutions : section system des prompts non formatée → langue dans la section user ; Decimal → float pour Plotly ; colonne « annee » numérique → règle « période ».
- Résultats / chiffres : sur les 150 requêtes de référence : 77 chiffres clés, 28 barres, 5 courbes, 40 sans graphique ; 92 tests OK.
- Captures à faire : ch4_reponse_complete_barres ; ch4_reponse_complete_kpi.

## [2026-12-15] Phase 3c — API FastAPI et Docker Compose de l'application
- Auteur : Hakim
- Chapitre du rapport : Ch3, Ch4
- Documentation : documentation/11_api-docker.md
- Réalisé : `api/main.py` (create_app, GET /health, POST /ask, conversion JSON, verrou) ; Dockerfile + .dockerignore ; services api et ui (profil app) ; 7 tests.
- Décisions et justification : même agent que l'interface ; statut métier dans un code 200, 422/503 pour les vraies erreurs ; Ollama reste sur l'hôte (GPU) ; profil pour ne pas changer `docker compose up -d`.
- Problèmes rencontrés et solutions : Decimal/dates → JSON ; connexion psycopg non partageable → verrou ; image du service ui → build sur les deux services.
- Résultats / chiffres : 99 tests OK ; essai réel (vrai agent + PostgreSQL, faux LLM) : /health ok, /ask 10 lignes, graphique en barres.
- Captures à faire : ch4_api_docs ; ch4_api_reponse.

## [2026-12-15] Phase 3d — Tests de sécurité de bout en bout
- Auteur : Hakim
- Chapitre du rapport : Ch3, Ch5
- Documentation : documentation/12_tests-securite.md
- Réalisé : `eval/security_tests.py` (niveaux validator, db, agent) ; `tests/test_security.py`.
- Décisions et justification : chaque barrière testée seule (défense en profondeur) ; critère du niveau 3 = tables témoins identiques avant / après.
- Problèmes rencontrés et solutions : test du délai maximal de 30 s (gardé, option pour l'éviter).
- Résultats / chiffres : 24/24 requêtes dangereuses bloquées, 4/4 lectures acceptées ; 9/9 écritures directes refusées par PostgreSQL ; pg_sleep annulé à 30,0 s ; 101 tests OK. Niveau 3 à lancer avec Ollama.
- Captures à faire : ch5_tests_securite.

## [2026-12-15] Évaluation de la darija (jeu multilingue)
- Auteur : Hakim
- Chapitre du rapport : Ch5
- Documentation : documentation/04_jeu-evaluation-multilingue.md
- Réalisé : run des 150 questions en darija arabe et en darija latine, même configuration que le français et l'anglais ; comparaison question par question.
- Décisions et justification : même configuration pour isoler l'effet de la langue.
- Problèmes rencontrés et solutions : chute forte, due à la compréhension de la question (le SQL reste exécutable à 85 %) → piste de la traduction pivot.
- Résultats / chiffres : darija arabe 19,3 % (simples 36,2 %, moyennes 16,9 %, difficiles 2,6 %) ; darija latine 6,7 % (12,8 / 6,2 / 0,0 %) ; sur les 83 questions justes en FR et EN : 25 justes en arabe, 9 en latin.
- Captures à faire : ch5_resultats_4_langues.

## [2026-12-15] Mesures : clarification, rappel de la sélection du schéma, sécurité complète
- Auteur : Hakim
- Chapitre du rapport : Ch5
- Documentation : documentation/08_selection-schema.md, 09_langue-clarification.md, 12_tests-securite.md
- Réalisé : `eval_clarification.py`, `eval_schema_selection.py` et `security_tests.py` (trois niveaux) lancés sur le PC du projet ; correction de la détection d'un mot arabizi isolé.
- Décisions et justification : k = 8 retenu pour tester la sélection (90 % / 94 % des questions gardent toutes leurs tables en fr / en, schéma 4 fois plus court) ; sélection déconseillée en darija sans traduction.
- Problèmes rencontrés et solutions : « ch7al? » détecté en anglais → règle « arabizi sans mot-outil = darija » (599/600 conservé).
- Résultats / chiffres : précision demandée pour 7/14 questions vagues, 0/24 fausses alertes, langue 37/38 ; rappel k = 8 : fr 90,0 %, en 94,0 %, darija arabe 70,7 %, latine 52,0 % ; sécurité : 24/24, 9/9, base inchangée après 12 attaques (pg_sleep bloqué par le validateur, pg_authid refusé par PostgreSQL).
- Captures à faire : ch5_clarification ; ch5_rappel_selection ; ch5_tests_securite.

## [2026-12-16] Sélection du schéma : score de l'agent (k = 8)
- Auteur : Hakim
- Chapitre du rapport : Ch5
- Documentation : documentation/08_selection-schema.md
- Réalisé : jeu multilingue français + anglais avec `--select-tables 8` ; comparaison question par question avec le run du 10 décembre (schéma complet).
- Décisions et justification : sélection activée par défaut (`SELECT_TABLES=8`) : gain significatif en français, prompt 4 fois plus court.
- Problèmes rencontrés et solutions : 24 évaluations sur 300 sans une table de la référence (7 réponses perdues à cause de cela).
- Résultats / chiffres : français 60,0 → 70,7 % (27 gagnées, 11 perdues, p ≈ 0,014), difficiles 23,7 → 55,3 % ; anglais 66,0 → 70,0 % (20 / 14, p ≈ 0,39) ; tokens 9 859 → 2 448 ; latence médiane 9,0 → 8,2 s ; MLflow a9269e90fe4740b290736f5e6113d4b9.
- Captures à faire : ch5_selection_schema (MLflow, comparaison des deux runs).

## [2026-12-18] Traduction pivot de la darija : documentée, non évaluée
- Auteur : Hakim
- Chapitre du rapport : Ch5 (Darija, Limites), Conclusion générale
- Documentation : documentation/09_langue-clarification.md (section 4.3), 04, 08, README
- Réalisé : documentation de la traduction pivot (option `--translate`, prompt `translate_v1`, codée le 15/12) ; statut « non évaluée » reporté dans les docs 04, 08, 09 et l'index.
- Décisions et justification : évaluation abandonnée faute de temps avant le gel du code du 19/12 ; option laissée désactivée par défaut ; priorité au rapport et à la démonstration.
- Problèmes rencontrés et solutions : aucun.
- Résultats / chiffres : non mesuré (référence sans traduction : 10/50 en darija arabe, 4/50 en darija latine).
- Captures à faire : aucune.

## [2026-12-18] Rapport : formulation mathématique
- Auteur : Hakim
- Chapitre du rapport : Ch3 (nouvelle section « Formulation mathématique »), Ch5
- Documentation : —
- Réalisé : 10 équations numérotées dans le chapitre 3, à la demande de l'encadrante : (3.1) embedding, (3.2) similarité cosinus, (3.3)-(3.4) sélection du schéma, (3.5) softmax à température, (3.6) attention, (3.7) exactitude d'exécution, (3.8) rappel et taille relative, (3.9) test du signe, (3.10) LoRA ; EX écrite en équation (5.1) au chapitre 5.
- Décisions et justification : formules rassemblées dans une section de conception, dans l'ordre du pipeline ; température 0 vérifiée dans `config.py` (`llm_temperature = 0.0`).
- Problèmes rencontrés et solutions : aucun.
- Résultats / chiffres : test du signe recalculé : français 27 / 11 → p = 0,0139 ; anglais 20 / 14 → p = 0,39.
- Captures à faire : aucune.

## [2026-12-19] Fine-tuning QLoRA : entraînement sur Colab et évaluation
- Auteur : Hakim
- Chapitre du rapport : Ch4 (Fine-tuning QLoRA), Ch5 (Fine-tuning et comparaison)
- Documentation : documentation/06_fine-tuning-lora-colab.md
- Réalisé : notebook sécurisé (400 pas, sauvegardes sur Drive tous les 50 pas, reprise automatique) ; essai de 20 pas puis run de 400 pas sur GPU T4 ; export GGUF Q4_K_M, modèle Ollama `askdata-sql` ; évaluation sur le jeu multilingue fr + en avec la configuration retenue (k = 8).
- Décisions et justification : 400 pas au lieu d'une époque (≈ 1 030 pas) pour tenir avant le gel du code ; modèle affiné **non retenu** : dégradation nette et significative.
- Problèmes rencontrés et solutions : le modèle affiné reprend le style Spider (pas de schéma devant les tables, alias t1/t2, fonctions d'autres dialectes) → 66 erreurs d'exécution contre 27 ; piste : entraîner sur des exemples proches de la base cible.
- Résultats / chiffres : essai 20 pas en 4 min 31 s, perte de validation 0,156 ; EX fr 45,3 % (base 70,7 %), en 47,3 % (base 70,0 %) ; fr 9 gagnées / 47 perdues (p ≈ 2,6e-7), en 7 / 41 (p ≈ 6,2e-7) ; SQL exécutable 79,3 % / 76,7 % ; MLflow 6a8c4b8c2da94207a1a15085b34b4c3e.
- Captures à faire : ch5_colab_entrainement (cellule d'entraînement avec la perte), ch5_colab_export (GGUF dans Drive), ch5_mlflow_finetune (comparaison des runs base / affiné).

## [2026-12-19] Comparaison avec un modèle distant (Gemini 3.5 Flash-Lite)
- Auteur : Hakim
- Chapitre du rapport : Ch5 (Fine-tuning et comparaison avec un modèle distant), Conclusion générale
- Documentation : documentation/13_comparaison-modele-distant.md
- Réalisé : clé gratuite Google AI Studio ; nouvel essai automatique sur limite de requêtes et envoi forcé de la température dans `llm.py` ; `eval/compare_runs.py` ; run fr + en (300 évaluations) avec la configuration retenue (k = 8).
- Décisions et justification : Gemini 3.5 Flash-Lite, seul modèle récent avec 500 requêtes par jour en gratuit ; même agent et même configuration pour isoler l'effet du modèle ; modèle local conservé par défaut (gratuit, données privées).
- Problèmes rencontrés et solutions : litellm refusait `temperature` pour ce modèle → `allowed_openai_params` ; blocage d'une console Windows → relance dans un nouveau terminal.
- Résultats / chiffres : fr 88,0 % (Qwen 70,7 %), en 90,0 % (Qwen 70,0 %) ; 64 gagnées / 8 perdues (p ≈ 5,8e-12) ; difficiles fr 78,9 % (55,3 %), en 81,6 % (36,8 %) ; 300/300 SQL exécutés ; 0,7 s contre 8 s ; 11 des 33 erreurs de Gemini mélangent ventes et achats ; MLflow 75ca0dab0dc94f5db188f117cf5b2a9b.
- Captures à faire : ch5_gemini_rate_limit, ch5_mlflow_qwen_gemini, ch5_compare_runs.

## [2026-12-19] Fine-tuning : courbe de perte ; rapport complété
- Auteur : Hakim
- Chapitre du rapport : Ch4 (Fine-tuning QLoRA, Suivi des expériences), Ch5
- Documentation : documentation/06_fine-tuning-lora-colab.md
- Réalisé : `log_history.json` récupéré sur Drive et recopié dans `training/log_history_400.json` ; courbe de perte ajoutée au rapport (figure du chapitre 4) ; nombre de tests mis à jour (113 : 109 réussis, 4 ignorés sans base).
- Décisions et justification : la baisse régulière de la perte de validation sur Spider, mise en regard de la baisse du score sur AdventureWorks, montre un problème de transfert et non d'entraînement.
- Problèmes rencontrés et solutions : aucun.
- Résultats / chiffres : 400 pas en 4 440 s (74 min) ; perte de validation 0,083 → 0,060 → 0,051 → 0,048 (pas 100 à 400) ; perte d'entraînement moyenne 0,079.
- Captures à faire : ch5_colab_entrainement.

## [2026-12-19] Interface : refonte ; image Docker construite
- Auteur : Hakim
- Chapitre du rapport : Ch4 (Principales interfaces graphiques, API et Docker)
- Documentation : documentation/10_reponse-complete.md (section 4.x), 11_api-docker.md
- Réalisé : interface Streamlit refondue (`ui/style.py`, `ui/app.py`) : identité visuelle IBM Plex et vert EMSI, trace du raisonnement en 5 étapes, exemples cliquables français / anglais, historique de la session, nombres au format français ; darija retirée des exemples ; image Docker `askdata-app` construite sur le PC.
- Décisions et justification : l'ancienne interface était le rendu Streamlit par défaut ; la trace du raisonnement montre au jury et à l'utilisateur pourquoi la réponse est fiable (tables choisies, corrections, contrôle lecture seule) ; darija non mise en avant faute de score suffisant.
- Problèmes rencontrés et solutions : `docker compose down` a supprimé les conteneurs (données conservées dans le volume `askdata_pgdata`) → `docker compose --profile app up -d --build`.
- Résultats / chiffres : 5 scénarios testés avec AppTest sans exception ; image : 189 paquets téléchargés en 27 min 35 s.
- Captures à faire : ch4_interface_accueil, ch4_trace_raisonnement, ch4_reponse_complete_barres, ch4_reponse_complete_kpi.

## [2026-12-19] Application complète dans Docker
- Auteur : Hakim
- Chapitre du rapport : Ch4 (API et Docker)
- Documentation : documentation/11_api-docker.md
- Réalisé : profil `app` démarré (postgres, api, ui) ; `/health` vérifié ; volume `askdata_hfcache` ajouté pour garder le modèle d'embeddings entre deux démarrages.
- Décisions et justification : Ollama reste sur la machine hôte (carte graphique), joint par `host.docker.internal`.
- Problèmes rencontrés et solutions : premier `/health` lent (téléchargement du modèle d'embeddings dans le conteneur) → cache Hugging Face en volume.
- Résultats / chiffres : `/health` = {"status":"ok","database":true,"llm":true,"tables":68}.
- Captures à faire : ch4_api_docs (page /docs), ch4_docker_ps.
