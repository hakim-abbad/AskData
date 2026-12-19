# Documentation technique — AskData

Un fichier par partie du projet, numéroté dans l'ordre de réalisation. Chaque fichier suit les 11 mêmes sections (objectif, réalisations, fichiers, fonctionnement, concepts, choix, lancement, résultats, problèmes, limites, lien avec le rapport) et doit se comprendre **sans lire le code**.

## Index

| N° | Fichier | Résumé |
|---|---|---|
| 00 | [00_initialisation.md](00_initialisation.md) | Socle du projet : structure du dépôt, environnement uv/Python 3.11 et dépendances, PostgreSQL 16 + pgvector en Docker avec rôle lecture seule, AdventureWorks chargé, Spider / BIRD dev / BIRD mini-dev téléchargés, nettoyés et vérifiés. |
| 01 | [01_baseline.md](01_baseline.md) | Baseline Text-to-SQL de bout en bout : extraction automatique du schéma, validateur sqlglot (SELECT/WITH seuls, LIMIT ajouté), exécution lecture seule avec timeout, agent question + schéma complet → qwen2.5-coder:7b (Ollama, via litellm), CLI, Streamlit, BIRD mini-dev chargé dans PostgreSQL, évaluation `eval/run_bird.py` + MLflow. **EX 42,8 %** sur les 500 questions. |
| 02 | [02_analyse-erreurs.md](02_analyse-erreurs.md) | Analyse des 286 erreurs de la baseline : 94 échecs techniques classés par cause (47 colonnes inexistantes), 192 erreurs de sens classées par forme du résultat, 30 cas annotés à la main (jointures, indice ignoré, colonnes en trop), plafond +3 points en ne renvoyant que les colonnes demandées, et ordre justifié des améliorations de la phase 2. |
| 03 | [03_agent-v2-auto-correction.md](03_agent-v2-auto-correction.md) | Agent v2 orchestré par LangGraph : prompt v2 (règles issues de l'analyse d'erreurs), boucle d'auto-correction jusqu'à 3 générations avec pistes de correction (colonnes proches, équivalents PostgreSQL), options --agent / --max-attempts pour l'ablation, interface et CLI mises à jour. **EX 47,4 %** (+4,6 points), échecs techniques 94 → 32. |
| 04 | [04_jeu-evaluation-multilingue.md](04_jeu-evaluation-multilingue.md) | Jeu d'évaluation propre au projet : 150 questions métier sur AdventureWorks en 4 versions parallèles (français, anglais, darija arabe, darija latin) avec une requête de référence commune vérifiée par exécution ; scripts de vérification et d'évaluation par langue. **EX 60,0 % en français, 66,0 % en anglais, 19,3 % en darija arabe, 6,7 % en darija latine** (agent v2 + schéma enrichi). |
| 05 | [05_schema-enrichi.md](05_schema-enrichi.md) | Schéma enrichi : descriptions utiles des colonnes (commentaires PostgreSQL, fichiers de BIRD) et valeurs réellement stockées (catégories complètes, exemples de noms), filtrées pour garder le prompt court ; prompt v3, option --enrich. **BIRD 50,6 %** (+3,2 points). |
| 06 | [06_fine-tuning-lora-colab.md](06_fine-tuning-lora-colab.md) | Fine-tuning QLoRA de qwen2.5-coder 7B sur Google Colab : 8 659 exemples Spider train convertis en PostgreSQL, notebook Unsloth, export GGUF et Modelfile Ollama. **Résultat négatif** : le modèle affiné fait 45,3 % (fr) et 47,3 % (en) contre 70,7 % et 70,0 % pour le modèle de base (style Spider, schémas oubliés) ; modèle de base conservé. |
| 07 | [07_exemples-dynamiques.md](07_exemples-dynamiques.md) | Exemples dynamiques : banque de 8 604 paires question → SQL (Spider train) encodées avec un modèle multilingue et stockées dans pgvector (index HNSW) ; les 3 plus proches de chaque question sont ajoutés au prompt (v4). Correction d'un piège de conversion touchant un tiers des requêtes Spider. **Résultat négatif : BIRD 49,0 %** (−1,6 point) → désactivé par défaut. |
| 08 | [08_selection-schema.md](08_selection-schema.md) | Sélection du schéma : pour chaque question, les tables les plus proches (même encodeur multilingue) + les tables « ponts » du graphe des clés étrangères ; mesure du rappel des tables sans LLM. **Jeu multilingue avec k = 8 : 70,7 % en français, 70,0 % en anglais.** |
| 09 | [09_langue-clarification.md](09_langue-clarification.md) | Détection de langue par règles (alphabet arabe, arabizi, mots-outils) : 599/600 sur le jeu multilingue ; clarification dans le même appel que le SQL (prompt v5), active dans l'interface ; traduction pivot darija → anglais (`--translate`) implémentée mais non évaluée. |
| 10 | [10_reponse-complete.md](10_reponse-complete.md) | Réponse complète : graphique choisi par règles (chiffre clé, barres, courbe ; 77 / 28 / 5 / 40 sans graphique sur les 150 requêtes de référence) et explication de 1 à 3 phrases dans la langue de la question (prompt answer_v1, repli déterministe). |
| 11 | [11_api-docker.md](11_api-docker.md) | API FastAPI (`GET /health`, `POST /ask` : SQL, lignes, graphique, explication en JSON), Dockerfile et services `api` / `ui` dans un profil Docker Compose `app`. |
| 12 | [12_tests-securite.md](12_tests-securite.md) | Tests de sécurité à trois niveaux : validateur (24/24 requêtes dangereuses bloquées), rôle PostgreSQL avec validateur contourné (9/9 écritures refusées, requête longue coupée à 30 s), agent face à 12 questions malveillantes (base comparée avant / après). |
| 13 | [13_comparaison-modele-distant.md](13_comparaison-modele-distant.md) | Comparaison avec un modèle distant gratuit (Gemini 3.5 Flash-Lite, même agent, même configuration) : **88,0 % en français et 90,0 % en anglais** contre 70,7 % et 70,0 % pour qwen2.5-coder 7B local (64 questions gagnées, 8 perdues sur 300), 0,7 s par question ; nouvel essai automatique sur limite de requêtes, script `eval/compare_runs.py`. |

## Vue d'ensemble du projet

**AskData** est un agent Text-to-SQL : l'utilisateur pose une question métier en français, en anglais ou en darija (écrite en alphabet arabe ou en lettres latines) ; l'agent la traduit en requête SQL, l'exécute sur une base PostgreSQL **en lecture seule**, et répond par un tableau, un graphique, une explication dans la langue de la question et le SQL utilisé.

Pipeline prévu (orchestré par LangGraph) :

```mermaid
flowchart LR
    Q[Question] --> L[Langue + clarification] --> R[Schéma pertinent RAG pgvector]
    R --> G[Génération SQL + exemples dynamiques] --> V[Validation sqlglot]
    V --> E[Exécution askdata_reader]
    E -->|erreur, 3 essais max| G
    E --> A[Réponse : tableau, graphique, explication, SQL]
```

État d'avancement :

| Partie | État | Ce qui existe |
|---|---|---|
| 00 Initialisation | terminée | Dépôt, environnement Python, PostgreSQL + pgvector, rôles, AdventureWorks chargé, BIRD mini-dev, scripts de vérification. |
| 01 Baseline | terminée | Couche base (`db/`), validateur SQL, agent baseline (sans RAG, exemples, auto-correction ni détection de langue), CLI `python -m askdata.agent`, interface Streamlit, base `bird_minidev`, script d'évaluation BIRD + MLflow. Score de référence : EX 42,8 % (simple 58,8 %, moderate 38,8 %, challenging 29,4 %). |
| 02 Analyse d'erreurs | terminée | `eval/analyze_errors.py`, résumé `*.errors.json`, échantillon annoté ; priorités de la phase 2 fixées. |
| 03 Agent v2 (auto-correction) | terminée | `GraphAgent` (LangGraph), `error_hints.py`, prompts `agent_v2` / `repair_v1`, 15 tests. BIRD : 43,8 % (1 essai), **47,4 %** (3 essais). |
| 04 Jeu multilingue | terminée | `data/eval/askdata_multilingue_v1.json` (150 × 4), `eval/check_eval_set.py`, `eval/run_askdata.py`. Français 60,0 %, anglais 66,0 %, darija arabe 19,3 %, darija latine 6,7 %. |
| 05 Schéma enrichi | terminée | `db/enrichment.py`, `render_schema(annotate=True)`, prompt `agent_v3`, 3 tests ; Streamlit l'utilise. BIRD **50,6 %**. |
| 06 Fine-tuning (Colab) | terminée : entraîné (400 pas, T4) et évalué ; non retenu (46,3 % contre 70,3 %) | `training/prepare_dataset.py` (8 227 train / 432 validation), `training/finetune_lora_colab.ipynb`, `training/Modelfile`. |
| 07 Exemples dynamiques | terminée — mesurée, écartée par défaut (BIRD 49,0 % contre 50,6 %) | `rag/` (embeddings, banque pgvector, recherche), `scripts/build_example_bank.py`, prompt `agent_v4`, option `--examples`, 6 tests. |
| 08 Sélection du schéma | terminée : k = 8 → français 70,7 % (au lieu de 60,0 %), anglais 70,0 % (au lieu de 66,0 %), prompt 4 fois plus court ; activée par défaut | `rag/schema_selector.py`, `eval/eval_schema_selection.py`, option `--select-tables`, 6 tests. |
| 09 Langue et clarification | terminée : détection 99,8 % ; précision demandée pour 50 % des questions vagues, 0 % de fausses alertes | `i18n/`, prompt `agent_v5`, statut `clarification`, `eval/eval_clarification.py`, 10 tests ; traduction pivot (`i18n/translate.py`, prompt `translate_v1`, 4 tests), non évaluée, désactivée par défaut. |
| 10 Réponse complète | terminée (qualité des explications à mesurer) | `agent/answer.py`, prompt `answer_v1`, Streamlit (explication, chiffre clé, Plotly), CLI `--explain`, 9 tests. |
| 11 API et Docker | terminée : image construite, profil `app` démarré, `/health` ok (base + Ollama) | `api/main.py`, `Dockerfile`, profil `app`, 7 tests. |
| 12 Tests de sécurité | terminée : 24/24, 9/9, base inchangée après 12 attaques contre l'agent | `eval/security_tests.py`, `tests/test_security.py`. | Chaque ajout sera mesuré contre la baseline (tableau d'ablations). |
| 13 Comparaison modèle distant | terminée : Gemini 3.5 Flash-Lite 88,0 % (fr) / 90,0 % (en) contre 70,7 % / 70,0 % en local ; modèle local conservé (gratuit, données privées) | `agent/llm.py` (nouvel essai sur 429), `eval/compare_runs.py`, 4 tests. |

Infrastructure actuelle : un conteneur `askdata-postgres` (PostgreSQL 16.16 + pgvector 0.8.7) contenant la base `adventureworks` (68 tables, 5 schémas métier), accessible à l'agent uniquement via le rôle `askdata_reader` (SELECT seul, double barrière vérifiée). Jeux d'évaluation, tous présents localement dans `data/raw/` (6,5 Go, non versionnés) : Spider 1.0 (7 000 questions train, 1 034 dev, jeu de test), BIRD dev (1 534 questions, 11 bases), BIRD mini-dev (500 questions en SQLite / MySQL / PostgreSQL ; 5 de ses bases diffèrent de BIRD dev, chaque jeu s'évalue sur ses propres bases). Jeu multilingue maison FR/EN/darija : `data/eval/askdata_multilingue_v1.json` (partie 04).

Depuis la phase 1, le même conteneur héberge aussi la base `bird_minidev` (75 tables réparties en 11 schémas, un par base BIRD, 3,9 millions de lignes, SELECT seul pour `askdata_reader`). Le LLM local est `qwen2.5-coder:7b` servi par Ollama ; les runs d'évaluation sont enregistrés dans MLflow (store local `sqlite:///mlflow.db`, expérience `askdata-bird-minidev`).

Tableau d'ablations (BIRD mini-dev, 500 questions, execution accuracy) :

| Configuration | EX | simple | moderate | challenging | Run MLflow |
|---|---|---|---|---|---|
| Baseline (qwen2.5-coder:7b, schéma complet + evidence) | 42,8 % | 58,8 % | 38,8 % | 29,4 % | `d85f979dac3b40448f5ef928d10164c5` |
| + prompt v2, mots réservés guillemetés (agent v2, 1 essai) | 43,8 % | 60,1 % | 39,6 % | 30,4 % | `01c5d6932fd442ee94de927228034d9e` |
| + auto-correction (agent v2, 3 essais) | **47,4 %** | 62,2 % | 44,0 % | 34,3 % | `fd93cb95897544de9788d99c9ac70665` |
| + schéma enrichi (prompt v3, `--enrich`) | **50,6 %** | 62,2 % | 49,2 % | 37,3 % | `7b9ff659c4a84c73960de1c9ca44995e` |
| + exemples dynamiques (prompt v4, `--examples 3`) — **écarté** | 49,0 % | 58,1 % | 48,8 % | 36,3 % | `eb36b2c1f0924489869e2e2438cecc2a` |
| + sélection du schéma (`--select-tables`) | sans effet sur BIRD (bases de 3 à 13 tables) ; mesurée sur AdventureWorks | | | | |
| + fine-tuning LoRA | à mesurer | | | | |

Voir aussi : [journal du rapport](../docs/rapport/JOURNAL.md) · [plan du rapport](../docs/rapport/PLAN_RAPPORT.md).
