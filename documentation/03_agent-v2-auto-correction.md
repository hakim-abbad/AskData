# 03 — Agent v2 : auto-correction et prompt v2 (phase 2b)

> Auteurs : Hakim Abbad El Andaloussi, Achraf El Khadrissi · Date : 2026-12-05 · Chapitres du rapport : Ch3, Ch5.2, Ch6

---

## 1. Objectif de la partie

L'analyse d'erreurs (partie 02) a montré que **94 réponses sur 500 (18,8 %)** échouent sur une erreur technique : SQL refusé ou rejeté par PostgreSQL, dont 47 colonnes inexistantes. La baseline s'arrête au premier échec, alors que le message d'erreur indique souvent la correction (« Perhaps you meant t1.consumption »). Elle a aussi montré des erreurs de sens évitables par de meilleures consignes : colonnes en trop (plafond +15 réponses), arrondis non demandés, indice `evidence` ignoré, fonctions SQLite.

Cette partie construit l'**agent v2**, qui :

1. part d'un **prompt v2** dont les règles découlent directement de l'analyse d'erreurs ;
2. **se corrige lui-même** : en cas d'échec, l'erreur est renvoyée au LLM avec des **pistes de correction** (noms de colonnes proches, équivalent PostgreSQL d'une fonction SQLite…), jusqu'à 3 générations au total ;
3. est **orchestré par LangGraph**, la brique prévue dans le cahier des charges pour enchaîner les étapes de l'agent.

Place dans le pipeline : elle réalise l'étape « auto-correction (3 essais max) » du pipeline global, autour des étapes génération / validation / exécution de la baseline, qui sont réutilisées telles quelles.

## 2. Ce qui a été réalisé

- **Prompt v2** (`agent_v2.md`) : 9 règles, dont 4 nouvelles issues de l'analyse d'erreurs (jointures utiles seulement, indice appliqué à la lettre, colonnes demandées seulement, pas d'arrondi et division protégée, fonctions PostgreSQL uniquement).
- **Prompt de correction** (`repair_v1.md`) : renvoie au LLM sa requête, l'erreur et les pistes.
- **Diagnostic enrichi** (`tools/error_hints.py`) : transforme un message d'erreur en pistes concrètes (12 fonctions SQLite/MySQL traduites, colonnes et tables proches, NULLIF, GROUP BY, CAST, `LIMIT a, b`).
- **Agent v2** (`agent/graph.py`, classe `GraphAgent`) : graphe LangGraph à 5 nœuds, trace de chaque tentative, dépendances injectables pour les tests.
- **Choix de l'agent par son nom** (`agent/factory.py`) : `baseline` ou `graph`.
- **CLI** : options `--agent` et `--max-attempts`, affichage des tentatives. **Streamlit** : utilise désormais l'agent v2, avec un panneau « Auto-correction » qui montre chaque tentative.
- **Évaluation** : `eval/run_bird.py --agent graph --max-attempts N` ; nouvelles métriques (tentatives moyennes, questions corrigées, corrigées et justes) ; nom de fichier, paramètres et tags MLflow distincts par configuration.
- **15 nouveaux tests** (diagnostic + agent, sans LLM ni base), 53 tests au total hors base.

## 3. Fichiers créés ou modifiés

```
src/askdata/
├── agent/
│   ├── graph.py                 (nouveau) GraphAgent : graphe LangGraph generate → validate → execute → record → repair
│   ├── factory.py               (nouveau) make_agent("baseline" | "graph")
│   ├── models.py                (modifié) AgentResult + attempts, trace
│   ├── __main__.py              (modifié) options --agent, --max-attempts ; affichage des tentatives
│   └── prompts/
│       ├── __init__.py          (modifié) section system facultative (prompt de correction)
│       ├── agent_v2.md          (nouveau) prompt v2
│       └── repair_v1.md         (nouveau) prompt de correction
├── tools/
│   └── error_hints.py           (nouveau) pistes de correction à partir d'un message d'erreur
└── ui/app.py                    (modifié) agent v2 + panneau des tentatives
eval/run_bird.py                 (modifié) --agent, --max-attempts, métriques de correction
tests/
├── test_error_hints.py          (nouveau) 8 tests du diagnostic
└── test_graph_agent.py          (nouveau) 7 tests de la boucle (LLM et base simulés)
```

## 4. Explication détaillée du fonctionnement

### 4.1 Le graphe

```mermaid
flowchart LR
    S([début]) --> G[generate<br/>appel LLM + extraction du SQL]
    G -->|LLM indisponible| F([fin])
    G --> V[validate<br/>sqlglot : lecture seule]
    V -->|accepté| E[execute<br/>askdata_reader]
    V -->|refusé ou pas de SQL| R[record<br/>note la tentative]
    E --> R
    R -->|succès, ou 3 tentatives atteintes| F
    R -->|échec et tentatives restantes| P[repair<br/>erreur + pistes ajoutées à la conversation]
    P --> G
```

L'**état** partagé entre les nœuds (`AgentState`) contient la conversation envoyée au LLM, le numéro de tentative, le dernier SQL, le statut, l'erreur, le résultat d'exécution, les compteurs (latence, tokens) et la **trace** (une entrée par tentative : SQL, statut, erreur).

| Nœud | Rôle | Entrée → sortie |
|---|---|---|
| `generate` | appelle le LLM avec toute la conversation, extrait le SQL | messages → `sql`, `raw`, `attempt + 1`, réponse ajoutée à la conversation |
| `validate` | validateur de la phase 1 (lecture seule, une instruction, LIMIT) | `sql` → `validated` ou `invalid_sql` + erreur |
| `execute` | exécute avec le rôle lecteur | `sql` → `ok` ou `execution_error` + message PostgreSQL |
| `record` | ajoute la tentative à la trace | état → `trace` |
| `repair` | construit le message de correction | erreur → message utilisateur ajouté à la conversation |

Le routage après `record` est la seule décision de la boucle :

```python
def _after_record(self, state: AgentState) -> str:
    if state["status"] in ("ok", "llm_error"):
        return END                                    # succès (ou LLM indisponible)
    return "repair" if state.get("attempt", 0) < self.max_attempts else END
```

### 4.2 Ce que voit le LLM lors d'une correction

La conversation **s'allonge** : le LLM revoit la question, sa propre réponse, puis le message de correction. Exemple réel produit par les tests (colonne mal orthographiée) :

```
[system]    règles du prompt v2
[user]      schéma + indice + question
[assistant] ```sql SELECT segmnt FROM customers ```
[user]      Your query failed.
            Query: SELECT segmnt FROM customers LIMIT 1000
            Error: column "segmnt" does not exist
            Hints:
            - N'utilise que des colonnes présentes dans le schéma.
            - colonnes proches de segmnt : segment (table customers)
            Write a corrected query ...
```

### 4.3 Le diagnostic enrichi (`tools/error_hints.py`)

`repair_hints(error, sql, schema)` renvoie une liste de pistes. Fonction pure : elle ne lit ni la base ni le LLM, seulement le message, le SQL et le schéma déjà extrait.

| Erreur détectée | Piste renvoyée |
|---|---|
| `column X does not exist` | si X existe dans une autre table : « la colonne X existe dans : table.X » (cas des alias inversés `t1`/`t2`) ; sinon les 3 noms de colonnes les plus proches (`difflib`) |
| `relation X does not exist` | tables au nom proche |
| `function strftime(...)` et 11 autres fonctions SQLite/MySQL | équivalent PostgreSQL (`EXTRACT`, `TO_CHAR`, `COALESCE`, `STRING_AGG`…) |
| `function round(double precision, integer)` | `ROUND(x::numeric, n)`, ou ne pas arrondir |
| `division by zero` | `x / NULLIF(y, 0)` |
| `must appear in the GROUP BY` | règle du GROUP BY |
| `is ambiguous` | préfixer par l'alias |
| `operator does not exist` | CAST explicite |
| `LIMIT a, b` dans le SQL | `LIMIT b OFFSET a` |

### 4.4 Le prompt v2 : chaque règle vient d'une erreur observée

| Règle du prompt v2 | Erreur observée (partie 02) |
|---|---|
| 3. Joindre seulement les tables utiles, en suivant les FK | 9 erreurs de jointure sur 30 annotées ; 34 prédictions lisent plus de tables que la référence |
| 4. Appliquer l'indice à la lettre | 6 cas sur 30 (ex. `MIN(birthday)` alors que l'indice dit l'inverse) |
| 5. Seulement les colonnes demandées, dans l'ordre | 30 réponses avec colonnes en trop, dont 15 contenant la bonne réponse |
| 6. Pas d'arrondi ; CAST AS REAL + NULLIF | 2 arrondis sur 30 ; 5 divisions par zéro |
| 7. Fonctions PostgreSQL uniquement | 21 erreurs de fonction ou d'opérateur |

### 4.5 Deux réglages pour une ablation propre

Le prompt v2 et la boucle de correction sont deux changements différents. Pour mesurer chacun :

| Configuration | Commande | Ce qu'on mesure |
|---|---|---|
| Baseline | `--agent baseline` | référence (42,8 %) |
| Prompt v2 seul | `--agent graph --max-attempts 1` | effet des nouvelles règles |
| Prompt v2 + correction | `--agent graph --max-attempts 3` | effet supplémentaire de la boucle |

## 5. Concepts techniques expliqués

**LangGraph.** Bibliothèque pour décrire un agent comme un **graphe** : des nœuds (fonctions Python) qui lisent et modifient un **état** partagé, et des arêtes, éventuellement conditionnelles, qui décident du nœud suivant. Une boucle (« corriger puis réessayer ») s'exprime naturellement par une arête qui revient en arrière, ce qu'une simple chaîne d'appels ne permet pas.

**État (state).** Dictionnaire typé transmis de nœud en nœud. Chaque nœud ne renvoie que les clés qu'il modifie ; LangGraph les fusionne dans l'état.

**Auto-correction (self-correction / self-debugging).** Technique où le modèle reçoit le retour d'un outil (ici le message d'erreur de PostgreSQL) et corrige sa propre sortie. Elle marche bien pour le Text-to-SQL car l'erreur est précise et vérifiable : on sait immédiatement si la nouvelle requête s'exécute.

**Ablation.** Mesurer un composant à la fois. Ici `--max-attempts 1` désactive la boucle sans changer le prompt.

**Injection de dépendances.** Le LLM et l'exécuteur SQL sont des paramètres de `GraphAgent` (`llm_fn`, `executor`). En test, on passe un faux LLM qui renvoie des réponses prévues et un faux exécuteur : on vérifie toute la logique de la boucle en 3 secondes, sans Ollama ni PostgreSQL.

**Distance entre chaînes (`difflib`).** Mesure de ressemblance entre deux mots, utilisée pour proposer `segment` quand le modèle écrit `segmnt`.

## 6. Choix techniques et alternatives écartées

| Choix | Pourquoi | Alternatives écartées |
|---|---|---|
| Corriger **après** l'exécution, à partir du message PostgreSQL | PostgreSQL détecte toutes les erreurs sans faux positif, en quelques millisecondes ; on enrichit ensuite son message | Vérifier les colonnes avec sqlglot avant d'exécuter : risque de faux positifs (alias, CTE) qui feraient « corriger » une requête juste |
| Conversation qui s'allonge (le LLM revoit sa réponse) | Le modèle voit précisément ce qu'il a écrit et ce qui ne va pas | Repartir de zéro avec seulement l'erreur : le modèle peut refaire la même faute ailleurs |
| 3 générations au maximum | Valeur du cahier des charges ; au-delà, le gain diminue et la latence augmente | Pas de limite : risque de boucle et de latence illimitée |
| Pistes de correction en français dans un prompt anglais | Les règles sont courtes et le modèle comprend les deux langues ; elles sont lisibles telles quelles dans la trace affichée à l'utilisateur | Tout traduire en anglais : moins lisible pour le binôme et l'encadrante |
| Pas de nouvelle tentative sur un résultat **vide** | Un résultat vide peut être juste ; relancer pousserait le modèle à « trouver » des lignes | Réessayer sur résultat vide : à mesurer plus tard comme ablation |
| Garder `BaselineAgent` inchangé | La baseline reste reproductible à l'identique pour le tableau d'ablations | Modifier la baseline : les anciens scores ne seraient plus comparables |

## 7. Comment lancer et tester

```bash
# Tests (sans base ni LLM)
uv run pytest -q tests/test_error_hints.py tests/test_graph_agent.py

# Une question, agent v2 (défaut)
uv run python -m askdata.agent "Quels sont les 5 produits les plus vendus ?"
uv run python -m askdata.agent "..." --agent baseline        # ancienne version, pour comparer

# Interface (agent v2, panneau « Auto-correction » quand il y a plusieurs tentatives)
uv run streamlit run src/askdata/ui/app.py --server.port 8502

# Évaluations BIRD mini-dev (≈ 1 h 30 à 2 h chacune sur la machine de développement)
uv run python eval/run_bird.py --agent graph --max-attempts 1     # prompt v2 seul
uv run python eval/run_bird.py --agent graph --max-attempts 3     # prompt v2 + correction

# Analyse d'erreurs du nouveau run, à comparer à la partie 02
uv run python eval/analyze_errors.py eval/results/<run>.jsonl
```

## 8. Résultats obtenus

Tests (exécutés le 2026-12-05) :

```
$ pytest -q (hors tests qui demandent la base)
53 passed
$ ruff check src eval tests scripts
All checks passed!
```

### Scores BIRD mini-dev (500 questions, qwen2.5-coder:7b, evidence fournie)

Runs exécutés le 5 et le 6 décembre 2026 sur la machine de développement (fichiers `eval/results/*.summary.json`, runs MLflow indiqués).

| Configuration | EX | simple (148) | moderate (250) | challenging (102) | SQL exécutable | erreurs d'exécution | Run MLflow |
|---|---|---|---|---|---|---|---|
| Baseline (prompt v1, partie 01) | 42,8 % | 58,8 % | 38,8 % | 29,4 % | 81,2 % | 92 | `d85f979d…` |
| Agent v2, 1 essai (`--max-attempts 1`) | 43,8 % | 60,1 % | 39,6 % | 30,4 % | 81,8 % | 87 | `01c5d693…` |
| **Agent v2, 3 essais (`--max-attempts 3`)** | **47,4 %** | **62,2 %** | **44,0 %** | **34,3 %** | **93,6 %** | **31** | `fd93cb95…` |

Lecture du tableau :

- **Prompt v2 seul : +1,0 point** (17 questions gagnées, 12 perdues par rapport à la baseline). Ce run inclut aussi les mots réservés entre guillemets (partie 04), qui débloquent la table `order` de la base `financial`.
- **Auto-correction : +3,6 points** (18 questions gagnées, **0 perdue** par rapport au run à 1 essai). Sur 495 questions sur 500, la première tentative est identique au run à 1 essai (température 0) : la différence vient bien de la boucle.
- Total : **+4,6 points** par rapport à la baseline (34 gagnées, 11 perdues).

Détail de la boucle (run à 3 essais) :

| Indicateur | Valeur |
|---|---|
| Questions terminées en une seule tentative | 410 |
| Questions avec 2 tentatives / 3 tentatives | 49 / 41 |
| Nombre moyen de tentatives | 1,26 |
| Questions corrigées (≥ 2 tentatives) | 90 |
| … dont SQL finalement exécuté | 58 |
| … dont **réponse juste** | **18** |
| Latence médiane / p95 | 9,4 s / 38,7 s (1 essai : 12,7 s / 25,3 s) |
| Tokens de prompt moyens / max | 1 260 / 6 464 (la conversation s'allonge à chaque correction) |

La médiane ne bouge pas (la plupart des questions ne passent qu'une fois dans la boucle) ; le p95 augmente parce que les questions corrigées font deux ou trois appels au LLM. La différence de médiane entre les deux runs (12,7 s contre 9,4 s) vient de la charge de la machine, pas de l'agent.

Scores par base (baseline → 1 essai → 3 essais) :

| Base | Baseline | 1 essai | 3 essais |
|---|---|---|---|
| superhero | 73,1 % | 78,8 % | 78,8 % |
| student_club | 66,7 % | 66,7 % | 72,9 % |
| european_football_2 | 41,2 % | 41,2 % | **51,0 %** |
| card_games | 44,2 % | 50,0 % | 50,0 % |
| debit_card_specializing | 50,0 % | 46,7 % | 50,0 % |
| codebase_community | 38,8 % | 44,9 % | 46,9 % |
| formula_1 | 36,4 % | 33,3 % | 36,4 % |
| thrombosis_prediction | 28,0 % | 30,0 % | 34,0 % |
| california_schools | 33,3 % | 33,3 % | 33,3 % |
| toxicology | 35,0 % | 30,0 % | 32,5 % |
| financial | 13,3 % | 13,3 % | **23,3 %** |

### Analyse d'erreurs du run à 3 essais (`eval/analyze_errors.py`)

| | Baseline | Agent v2, 3 essais |
|---|---|---|
| Échecs techniques | 94 | **32** (dont 18 colonnes inexistantes, 6 fonctions) |
| Erreurs de sens | 192 | **231** |
| … résultat vide | 36 | 42 |
| … mêmes colonnes, valeurs différentes | 93 | 117 |
| … colonnes en trop | 30 | 33 |
| Plafond « seulement les colonnes demandées » | +15 | +16 |

Conclusion importante pour la suite : la boucle transforme deux tiers des échecs techniques en requêtes qui s'exécutent, mais **la plupart deviennent des erreurs de sens** (58 corrigées et exécutées, 18 justes). Corriger la syntaxe ne suffit pas quand le modèle ne sait pas quelle colonne ou quelle valeur utiliser : c'est la cible de l'enrichissement du schéma (partie 05) et des exemples dynamiques.

Remarque : le fichier PostgreSQL de BIRD mini-dev contient deux questions en double (identifiants 137 et 138, base `financial`) ; elles comptent deux fois dans les 500, comme dans tous nos runs, ce qui garde les comparaisons cohérentes.

## 9. Problèmes rencontrés et solutions

| Problème | Solution |
|---|---|
| Le chargeur de prompts exigeait une section `system`, inutile pour le prompt de correction | Section `system` rendue facultative ; les prompts existants ne changent pas |
| Tester la boucle sans Ollama ni PostgreSQL | LLM et exécuteur injectables ; faux LLM qui renvoie une suite de réponses prévues |
| Mesurer séparément le prompt et la boucle | `--max-attempts 1` = prompt v2 sans boucle |
| Le run à 3 essais s'est arrêté à la question 231 sur `TypeError: unhashable type: 'list'` : le modèle avait écrit un `ARRAY_AGG`, psycopg renvoie alors une liste Python que le comparateur ne savait pas mettre dans un ensemble | `_norm_value` (eval/run_bird.py) convertit les listes et objets JSON en tuples ; reprise avec `--resume`, sans refaire les 230 questions déjà évaluées |
| Run interrompu plusieurs fois (extinction du PC) | Arrêt par Ctrl+C puis `--resume <fichier>.jsonl` avec les mêmes options ; chaque question est écrite dès qu'elle est finie. La durée enregistrée (2 375 s) ne compte que la dernière session, car les sessions arrêtées par Ctrl+C n'écrivent pas de résumé |

## 10. Limites connues et prochaines étapes

- La correction ne traite que les erreurs **visibles** (refus, erreur PostgreSQL). Les **erreurs de sens** (38,4 % de la baseline : mauvaise jointure, mauvaise valeur) ne déclenchent rien : elles seront visées par l'enrichissement du schéma (descriptions et valeurs de colonnes) puis par les exemples dynamiques.
- Chaque correction ajoute un appel au LLM : médiane inchangée (9,4 s) mais p95 de 25 s à 39 s.
- 40 des 58 requêtes « réparées » s'exécutent mais donnent une réponse fausse : la boucle ne voit pas les erreurs de sens.
- Le modèle peut « réparer » une requête en changeant aussi sa logique ; l'analyse d'erreurs du nouveau run dira si des réponses justes deviennent fausses.

Prochaine étape : **2c — enrichissement du schéma** (descriptions de colonnes fournies par BIRD, valeurs d'exemple des colonnes texte).

## 11. Lien avec le rapport

- **Ch3 Conception** : diagramme du graphe (4.1), tableau des nœuds, choix de la correction après exécution (section 6).
- **Ch5.2 Implémentation** : `GraphAgent`, diagnostic enrichi, prompts v2 et de correction (en annexe).
- **Ch6 Évaluation** : lignes « prompt v2 » et « prompt v2 + correction » du tableau d'ablations ; tableau 4.4 qui relie chaque règle du prompt à une erreur mesurée.

Captures d'écran à faire (à ranger dans `docs/rapport/captures/`) :

| Fichier | Contenu |
|---|---|
| `ch5_streamlit_autocorrection.png` | Interface avec une question corrigée : panneau « Auto-correction » ouvert |
| `ch5_cli_autocorrection.png` | CLI montrant « Auto-correction : 2 tentatives » |
| `ch6_bird_v2_a1.png` / `ch6_bird_v2_a3.png` | Fin des deux runs d'évaluation |
