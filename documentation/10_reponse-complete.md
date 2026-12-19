# 10 — Réponse complète : graphique automatique et explication dans la langue

> Auteurs : Hakim Abbad El Andaloussi, Achraf El Khadrissi · Date : 2026-12-15 · Chapitres du rapport : Ch3, Ch4, Ch5

---

## 1. Objectif de la partie

Le cahier des charges termine le pipeline par une **réponse complète** : tableau, graphique, explication dans la langue de la question et SQL affiché. Jusqu'ici, l'interface affichait seulement le SQL et le tableau. Un utilisateur métier lit plus vite « En 2024, 12 443 commandes ont été passées » ou un graphique en barres qu'un tableau brut.

Cette partie ajoute l'étape finale, **après** l'exécution : elle ne modifie ni le SQL ni le résultat, donc elle ne change pas l'exactitude mesurée (EX).

## 2. Ce qui a été réalisé

- `suggest_chart()` : choix du graphique par des **règles déterministes** (chiffre clé, barres, courbe ou rien), sans appel au LLM.
- `chart_data()` : données prêtes pour Plotly (nombres convertis, barres limitées aux 25 plus grandes valeurs, courbe triée).
- `explain()` : explication de 1 à 3 phrases dans la langue détectée, par un second appel au LLM (prompt `answer_v1`), avec une **phrase de repli** déterministe si le LLM ne répond pas ou répond mal.
- `build_answer()` : réunit les deux à partir d'un `AgentResult`.
- Interface Streamlit : explication (encadré vert), chiffre clé (`st.metric`) ou graphique Plotly, puis le tableau.
- **Refonte de l'interface (2026-12-19)** : identité visuelle propre (`src/askdata/ui/style.py`) au lieu du rendu Streamlit par défaut, **trace du raisonnement** (les étapes réellement suivies par l'agent pour la question), exemples cliquables classés par langue, historique de la session, nombres au format français, messages d'erreur qui disent quoi faire. La darija n'est plus mise en avant dans l'interface (scores trop faibles : 19,3 % et 6,7 %), mais elle reste détectée.
- CLI : option `--explain`. Configuration : `EXPLAIN=1` (défaut) / `0`.
- 9 tests (92 au total hors base).

## 3. Fichiers créés ou modifiés

```
src/askdata/agent/answer.py            (nouveau) graphique + explication
src/askdata/agent/prompts/answer_v1.md (nouveau) prompt de l'explication
src/askdata/ui/app.py                  (modifié) explication, chiffre clé, graphique Plotly ; refondu le 2026-12-19
src/askdata/ui/style.py                (nouveau, 2026-12-19) couleurs, typographie et feuille de style de l'interface
.streamlit/config.toml                 (modifié) thème de base, barre d'outils minimale
src/askdata/agent/__main__.py          (modifié) option --explain
src/askdata/config.py, .env.example    (modifiés) EXPLAIN
tests/test_answer.py                   (nouveau) 9 tests
```

## 4. Explication détaillée du fonctionnement

```mermaid
flowchart LR
    R[AgentResult statut ok<br/>colonnes + lignes] --> C[suggest_chart<br/>règles]
    R --> E[explain<br/>LLM, prompt answer_v1]
    E -->|échec, code, texte trop long| F[phrase de repli<br/>dans la langue]
    C --> UI[Interface : explication,<br/>chiffre clé ou graphique, tableau]
    E --> UI
    F --> UI
```

### 4.1 Choix du graphique (`suggest_chart`)

Chaque colonne est classée `num` (toutes les valeurs sont des nombres), `time` (dates) ou `text`. Puis, dans l'ordre :

| Forme du résultat | Graphique | Exemple réel |
|---|---|---|
| 1 ligne, 1 colonne numérique | **chiffre clé** (`kpi`) | « Combien de commandes en 2024 ? » → `count` |
| ≥ 2 lignes, une date + un nombre, ou un nombre nommé année / mois / date + un autre nombre | **courbe** (`line`) | « Montant total dû par année » → `annee`, `total` |
| ≥ 2 lignes, un texte + un nombre | **barres** (`bar`), 25 plus grandes au maximum | « Commandes par territoire » → `name`, `nb` |
| autre (texte seul, une seule ligne non numérique, résultat vide) | **rien** (le tableau suffit) | « Quel territoire a le montant le plus élevé ? » → `name` |

```python
def suggest_chart(columns, rows):
    kinds = _column_kinds(columns, rows)          # num / time / text par colonne
    if len(rows) == 1 and len(columns) == 1 and kinds[0] == "num":
        return ChartSpec(kind="kpi", ...)         # un seul chiffre : on l'affiche en grand
    if times and nums:      return ChartSpec(kind="line", ...)
    if period_nums and len(nums) >= 2: return ChartSpec(kind="line", ...)  # annee=2023, 2024...
    if texts and nums:      return ChartSpec(kind="bar", ...)  # tronqué à 25 barres si besoin
    return ChartSpec(kind="none", ...)
```

### 4.2 Explication (`explain`)

Le prompt `answer_v1` reçoit la question, la requête (pour le contexte), le nombre de lignes, les 10 premières lignes et la **langue de réponse** (celle détectée en partie 09). Les règles : 1 à 3 phrases, au plus 3 valeurs citées, ne pas parler de SQL, ne rien inventer, écrire la darija dans le même alphabet que la question.

La réponse du LLM est refusée (et remplacée par la phrase de repli) si elle est vide, contient un bloc de code ou dépasse 800 caractères. Phrases de repli : « La requête a renvoyé N ligne(s). », « The query returned N row(s). », et leurs versions en darija arabe et latine.

### 4.x Interface (refonte du 2026-12-19)

La page suit l'ordre de la lecture : la question (grande zone de saisie et exemples cliquables en français et en anglais), puis la **trace du raisonnement**, puis la réponse.

La trace est construite à partir de l'`AgentResult` par `trace_html()` ; ce sont des étapes réelles, numérotées parce qu'elles se suivent :

| Étape | Contenu | Couleur |
|---|---|---|
| 1. Langue détectée | `result.language` | vert |
| 2. Tables retenues | `len(result.tables)` sur 68 (sélection du schéma) | vert |
| 3. Requête générée | « du premier coup » ou « corrigée en N essais » (`result.attempts`) | vert ou ocre |
| 4. Contrôle | « lecture seule », ou « bloquée » si le validateur refuse | vert ou rouge |
| 5. Exécution | nombre de lignes et durée côté base, ou « refusée par la base » | vert ou rouge |

Une demande de précision s'arrête après l'étape 1 (encadré ocre avec la question posée à l'utilisateur).

Choix visuels (`style.py`) : typographie IBM Plex (Plex Sans pour l'interface, Plex Sans Arabic pour un texte en alphabet arabe, Plex Mono seulement pour le SQL) ; fond gris-vert froid, encre bleu nuit, **vert de l'EMSI** comme seule couleur d'action, ocre pour les corrections, rouge brique pour les refus ; chiffre clé en très grand ; barres horizontales triées ; nombres au format français (espace fine, virgule décimale). Les détails techniques (requête SQL, corrections successives, tables envoyées, réponse brute) sont repliés sous la réponse.

L'état de la page (dernière réponse, historique des questions) est gardé dans `st.session_state` ; un clic sur un exemple ou sur une question de l'historique la pose directement (callback `ask()`).

## 5. Concepts techniques expliqués

**Visualisation automatique.** Choisir un graphique à partir des seules données : on regarde le *type* de chaque colonne (catégorie, nombre, temps) et le nombre de lignes. Une catégorie + un nombre = barres ; du temps + un nombre = courbe ; un seul nombre = chiffre clé.

**Génération de texte à partir de données (data-to-text).** Le LLM ne calcule rien : il reformule des valeurs qu'on lui donne. C'est pour cela qu'on lui envoie le résultat réel et qu'on lui interdit d'inventer.

**Repli déterministe (fallback).** Quand une étape non déterministe (le LLM) peut échouer, on prévoit une réponse simple et sûre, pour que l'interface reste utilisable.

## 6. Choix techniques et alternatives écartées

| Choix | Pourquoi | Alternative écartée |
|---|---|---|
| Graphique choisi par règles | instantané, explicable, testable, aucun risque d'erreur du LLM | demander au LLM le type de graphique : un appel de plus, résultat variable |
| Explication par un 2e appel LLM | la seule façon d'obtenir une phrase naturelle, en darija comprise | gabarits de phrases : rigides, impossibles à écrire pour toutes les formes de résultat |
| Activable (`EXPLAIN`) | ajoute ~2 à 5 s ; on peut le couper sur une petite machine | toujours actif |
| Hors évaluation EX | ne change pas le SQL ni le résultat | — |

## 7. Comment lancer et tester

```bash
uv run pytest -q tests/test_answer.py
uv run python -m askdata.agent "Combien de commandes par territoire ?" --enrich --explain
uv run streamlit run src/askdata/ui/app.py --server.port 8502
```

Sortie attendue de la CLI (après le tableau) : `Graphique proposé : bar (une colonne de catégories et une colonne numérique)` puis `Explication (llm) : ...`.

## 8. Résultats obtenus

- Tests : 92 réussis, 4 ignorés (base absente), ruff OK.
- Refonte de l'interface vérifiée avec `streamlit.testing` (AppTest) et un agent simulé, sur cinq cas : chiffre clé, graphique en barres après correction, demande de précision, échec d'exécution, question en anglais ; clic sur un exemple et historique : aucune exception.
- Choix du graphique appliqué aux **résultats réels des 150 requêtes de référence** du jeu multilingue (exécutées sur une copie d'AdventureWorks) : **77 chiffres clés, 28 barres, 5 courbes, 40 sans graphique**. Les 40 « sans graphique » sont des listes de noms ou des réponses d'une ligne non numériques (par exemple un nom de territoire ou une date), pour lesquelles le tableau suffit.

**RESULTATS_A_COMPLETER** : qualité des explications sur un échantillon (par langue) et latence ajoutée, mesurées avec Ollama sur le PC du projet.

## 9. Problèmes rencontrés et solutions

| Problème | Solution |
|---|---|
| La section `system` des prompts n'est pas remplie par `format()` (seule la section `user` l'est) | Langue de réponse placée dans la section `user` (« Answer language: ... ») |
| Valeurs `Decimal` de PostgreSQL non acceptées telles quelles par Plotly | Conversion en `float` dans `chart_data()` |
| Une colonne `annee` est numérique : elle aurait donné des barres au lieu d'une courbe | Règle « nombre nommé comme une période » → axe des x de la courbe |

## 10. Limites connues et prochaines étapes

- Une seule série par graphique (la première colonne numérique).
- L'explication dépend du modèle 7B : elle peut être maladroite en darija.
- Le choix « courbe » repose aussi sur le nom de la colonne (année, mois, date…).
- Prochaine étape : l'API FastAPI (partie 11) renvoie la même réponse complète en JSON.

## 11. Lien avec le rapport

- **Ch3 Conception** : dernière étape du diagramme d'activité.
- **Ch4 Réalisation** : section « Composants de la version finale ».
- **Ch5 Évaluation** : répartition des graphiques sur les 150 requêtes.

Captures d'écran à faire (nouvelle interface) : `ch4_interface_accueil.png`, `ch4_trace_raisonnement.png` (question corrigée en 2 essais), `ch4_reponse_complete_barres.png` (question « commandes par territoire »), `ch4_reponse_complete_kpi.png` (question « combien de commandes en 2024 »).
