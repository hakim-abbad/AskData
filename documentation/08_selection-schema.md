# 08 — Sélection du schéma (RAG sur les tables)

> Auteurs : Hakim Abbad El Andaloussi, Achraf El Khadrissi · Date : 2026-12-15 · Chapitres du rapport : Ch2, Ch3, Ch5.2, Ch6

---

## 1. Objectif de la partie

Sur AdventureWorks (68 tables), chaque appel au LLM envoie le schéma enrichi complet, soit ≈ 26 300 caractères (≈ 7 000 tokens), alors qu'une question n'utilise en moyenne que 1,5 table (4 au maximum dans notre jeu). Un prompt aussi long coûte du temps de calcul et noie les bonnes tables parmi 66 inutiles.

La sélection du schéma garde, pour chaque question, seulement les tables utiles et les tables qui servent à les relier. C'est l'étape « sélection du schéma (RAG) » du pipeline du cahier des charges, juste avant la construction du prompt.

## 2. Ce qui a été réalisé

- `SchemaSelector` (`src/askdata/rag/schema_selector.py`) : encode une phrase par table, garde les k tables les plus proches de la question, ajoute les tables « ponts » par le plus court chemin dans le graphe des clés étrangères, plafonne à 14 tables, retire les FK vers des tables absentes.
- Commentaires PostgreSQL des tables lus dans `Table.description` (`add_table_comments`) : les 68 tables d'AdventureWorks en ont un. Ils servent à la sélection, pas au prompt.
- Encodeur : préfixe `passage:` pour les tables et `query:` pour les questions (convention des modèles E5) ; tourne sur le processeur par défaut (`EMBEDDING_DEVICE=cpu`), car la carte graphique de 4 Go est occupée par le LLM.
- Agent : option `select_tables` ; la liste des tables envoyées est gardée dans `AgentResult.tables`.
- Option `--select-tables K` dans la CLI, `eval/run_bird.py` et `eval/run_askdata.py` ; `SELECT_TABLES` pour l'interface, qui affiche « Tables envoyées au LLM ».
- `eval/eval_schema_selection.py` : mesure en une minute, **sans LLM**, si les tables de la requête de référence sont bien gardées, pour plusieurs valeurs de k et pour chaque langue.
- 6 tests (72 au total).

## 3. Fichiers créés ou modifiés

```
src/askdata/rag/schema_selector.py   (nouveau) table_text, SchemaSelector (sélection + ponts + sous-schéma)
src/askdata/db/schema.py             (modifié) Table.description
src/askdata/db/enrichment.py         (modifié) add_table_comments : commentaires des tables
src/askdata/rag/embeddings.py        (modifié) encode(..., kind="query" | "passage")
src/askdata/agent/graph.py           (modifié) options select_tables / embedder, schéma choisi par question
src/askdata/agent/models.py          (modifié) AgentResult.tables
src/askdata/agent/__main__.py        (modifié) --select-tables
src/askdata/config.py, .env.example  (modifiés) SELECT_TABLES, EMBEDDING_DEVICE
src/askdata/ui/app.py                (modifié) sélection si SELECT_TABLES > 0, panneau des tables
eval/eval_schema_selection.py        (nouveau) rappel des tables sans LLM
eval/run_bird.py, eval/run_askdata.py (modifiés) --select-tables, tables dans le JSONL, MLflow
tests/test_schema_selector.py        (nouveau) 6 tests
```

## 4. Explication détaillée du fonctionnement

```mermaid
flowchart LR
    subgraph Démarrage [Au démarrage de l'agent]
      S[schéma + commentaires<br/>des tables] --> T[une phrase par table]
      T --> V[68 vecteurs « passage »]
    end
    subgraph Question [Pour chaque question]
      Q[question] --> QV[vecteur « query »]
      QV --> K[k tables les plus proches]
      V --> K
      K --> P[+ tables ponts<br/>plus court chemin FK]
      P --> R[sous-schéma rendu<br/>FK internes seulement]
      R --> L[prompt du LLM]
    end
```

### 4.1 La phrase qui décrit une table

```python
def table_text(t: Table) -> str:
    # « Table sales salesorderheader. General sales order information. Columns: salesorderid,
    #   status (1 = In process; ... 5 = Shipped ...), customerid, totaldue (Computed as ...) »
```

Le nom (les `_` remplacés par des espaces), le commentaire de la table et les colonnes avec leur description (si le schéma est enrichi). Le modèle multilingue rapproche cette phrase de « Quel est le montant total des commandes expédiées ? » même si la question est en français.

### 4.2 Les tables ponts

Une question sur « les employés par département » a besoin de `humanresources.employee` et `humanresources.department`, mais la jointure passe par `humanresources.employeedepartmenthistory`. Si cette table n'est pas dans le prompt, le LLM ne peut pas écrire la bonne requête. Pour chaque table choisie, on cherche le plus court chemin (parcours en largeur) vers le groupe déjà gardé dans le graphe des clés étrangères, et on ajoute les tables du chemin.

```python
for i in chosen[1:]:
    path = self._path(i, kept)                 # tables entre i et le groupe déjà gardé
    add = set(path) if path else {i}
    if len(kept | add) <= self.max_tables:     # plafond : 14 tables
        kept |= add
```

### 4.3 Quand la sélection ne s'applique pas

En dessous de 15 tables, le schéma est déjà court : pas de sélection (les bases BIRD ont 3 à 13 tables). L'option sert donc surtout à AdventureWorks et à de vraies bases d'entreprise.

### 4.4 Pourquoi les vecteurs des tables restent en mémoire

68 phrases s'encodent en moins d'une seconde au démarrage, et les vecteurs sont ainsi toujours conformes au schéma réel (une table ajoutée est prise en compte au redémarrage). La banque d'exemples, elle, compte 8 604 lignes calculées une fois : elle est stockée et indexée dans pgvector.

## 5. Concepts techniques expliqués

**Sélection du schéma (schema pruning).** Retirer du prompt les tables inutiles pour une question. C'est une forme de RAG : on cherche d'abord ce qui est utile, puis on génère.

**Rappel (recall).** Part des tables nécessaires qui ont bien été gardées. Ici le « rappel complet » est la part des questions pour lesquelles **toutes** les tables de la requête de référence sont gardées : si une seule manque, la bonne réponse devient impossible.

**Graphe des clés étrangères.** Chaque table est un nœud, chaque FK une arête. Le plus court chemin entre deux tables donne les tables à joindre.

**Encodage asymétrique.** Les modèles E5 distinguent une recherche (« query: ») d'un document cherché (« passage: »). Une question courte et une description longue de table sont ainsi comparées correctement.

## 6. Choix techniques et alternatives écartées

| Choix | Pourquoi | Alternatives écartées |
|---|---|---|
| Similarité question ↔ phrase de table (même modèle que les exemples) | rapide (< 50 ms par question), multilingue, aucun appel LLM | demander au LLM les tables utiles : un appel de plus par question (≈ 9 s) ; correspondance de mots : échoue quand la question est en français et les tables en anglais |
| Ajout des tables ponts par plus court chemin FK | garde les jointures possibles | ajouter tous les voisins FK : `salesorderheader` a 8 FK, le schéma regrossirait |
| Vecteurs des tables en mémoire | 68 tables, < 1 s, toujours à jour | table pgvector : utile seulement pour des milliers de tables |
| Pas de sélection sous 15 tables | le schéma est déjà court, le risque d'oublier une table l'emporte | sélection partout |
| Option désactivée par défaut (`SELECT_TABLES=0`) | elle n'est activée qu'après mesure | activation sans mesure |

## 7. Comment lancer et tester

```bash
# 1. Rappel des tables, sans LLM (≈ 1 minute) : choisir k
uv run python eval/eval_schema_selection.py
# 2. Une question, en voyant le prompt réduit
uv run python -m askdata.agent "Combien d'employés travaillent dans chaque département ?" --enrich --select-tables 6 --show-prompt
# 3. Évaluation complète du jeu AdventureWorks avec la valeur de k retenue
uv run python eval/run_askdata.py --agent graph --enrich --select-tables 6 --langs fr en
# Tests
uv run pytest -q tests/test_schema_selector.py
```

## 8. Résultats obtenus

Mesuré pendant le développement (2026-12-15) :

- Les 150 requêtes de référence du jeu multilingue utilisent 1,5 table en moyenne (90 questions à 1 table, 47 à 2, 9 à 3, 4 à 4) ; toutes leurs tables existent dans le schéma lu.
- Les 68 tables d'AdventureWorks ont un commentaire PostgreSQL.
- Chaîne complète vérifiée sur une copie d'AdventureWorks avec un encodeur de test (sans le vrai modèle) : sélection, tables ponts, prompt réduit de 26 308 à environ 3 100 caractères pour 8 tables gardées. Ces chiffres ne mesurent pas la qualité (encodeur factice).
- Tests : 72 réussis, 4 ignorés (ils demandent la base), ruff OK.

### Rappel des tables avec le vrai modèle d'embeddings (2026-12-15)

`eval/eval_schema_selection.py` sur le PC du projet (`multilingual-e5-small`, 150 questions × 4 langues). « Toutes les tables » = part des questions dont **toutes** les tables de la référence sont gardées ; « tables » = nombre moyen de tables envoyées (ponts compris) ; « taille » = taille du schéma envoyé par rapport au schéma enrichi complet (26 321 caractères).

| Langue | k | Toutes les tables | Rappel moyen | Tables | Taille |
|---|---|---|---|---|---|
| français | 3 | 70,0 % | 79,9 % | 4,7 | 11 % |
| français | 6 | 85,3 % | 90,3 % | 8,7 | 19 % |
| français | **8** | **90,0 %** | 93,8 % | 10,9 | 23 % |
| français | 10 | 91,3 % | 94,6 % | 12,7 | 26 % |
| anglais | 3 | 82,0 % | 88,9 % | 4,6 | 11 % |
| anglais | 6 | 90,7 % | 94,5 % | 8,7 | 19 % |
| anglais | **8** | **94,0 %** | 96,7 % | 10,8 | 23 % |
| anglais | 10 | 95,3 % | 97,1 % | 12,6 | 26 % |
| darija arabe | 8 | 70,7 % | 79,1 % | 13,0 | 27 % |
| darija latine | 8 | 52,0 % | 60,5 % | 13,5 | 26 % |

(Le fichier `eval/results/schema_selection_20261215-192616.summary.json` contient aussi k = 4, 5 et toutes les valeurs pour la darija.)

Lecture :

- **k = 8** est le meilleur compromis en français et en anglais : 90 à 94 % des questions gardent toutes leurs tables, avec un schéma 4 fois plus court (23 %). Au-delà, le gain de rappel est faible (+1,3 point à k = 10) pour 2 tables de plus.
- Le rappel n'est jamais de 100 % : pour environ 10 % des questions en français, une table nécessaire serait retirée, ce qui rend la bonne réponse impossible. La sélection n'est donc intéressante que si le prompt plus court compense par ailleurs (moins de confusion, réponse plus rapide) ; c'est ce que mesure le run suivant.
- En **darija**, le rappel est bien plus faible (52 à 71 % à k = 8) : comme le modèle de langage, l'encodeur comprend mal la darija. La sélection n'est donc pas recommandée en darija sans traduction préalable (la traduction pivot de la partie 09 est appliquée **avant** la sélection et pourrait l'améliorer, mais cet effet n'a pas été mesuré).

### Score de l'agent avec la sélection (k = 8) — 2026-12-15

`uv run python eval/run_askdata.py --agent graph --enrich --select-tables 8 --langs fr en` sur le PC du projet (run MLflow `a9269e90fe4740b290736f5e6113d4b9`, 54,9 min), comparé au run du 10 décembre **identique sauf la sélection** (schéma complet).

| | EX global | simples (47) | moyennes (65) | difficiles (38) | SQL exécutable | latence médiane |
|---|---|---|---|---|---|---|
| Français, schéma complet | 60,0 % | 93,6 % | 56,9 % | 23,7 % | 85,3 % | |
| **Français, k = 8** | **70,7 %** | 87,2 % | 67,7 % | **55,3 %** | 92,0 % | 8,3 s |
| Anglais, schéma complet | 66,0 % | 91,5 % | 63,1 % | 39,5 % | 86,7 % | |
| **Anglais, k = 8** | **70,0 %** | 97,9 % | 69,2 % | 36,8 % | 90,0 % | 8,2 s |

Comparaison question par question :

| Langue | Avant → après | Gagnées | Perdues | Test du signe |
|---|---|---|---|---|
| Français | 90 → 106 | 27 | 11 | p ≈ 0,014 (significatif) |
| Anglais | 99 → 105 | 20 | 14 | p ≈ 0,39 (non significatif) |

- Tokens envoyés au LLM par question (toutes tentatives) : **9 859 → 2 448** en moyenne (÷ 4) ; latence médiane 9,0 → 8,2 s ; 10,9 tables envoyées en moyenne.
- Pour 24 évaluations sur 300, une table de la référence n'est pas envoyée ; 5 d'entre elles sont quand même justes (une autre table donne le même résultat). Sur les 25 réponses perdues, 7 s'expliquent par une table manquante ; les autres sont des changements de formulation du modèle.

Lecture : la sélection **améliore nettement** l'agent, surtout en français (+10,7 points, gain significatif) et sur les questions difficiles en français (23,7 → 55,3 %). Un prompt quatre fois plus court laisse moins d'occasions au petit modèle de se perdre dans des tables voisines (par exemple `sales.customer`, `person.person` et `sales.store`). Le gain en anglais (+4 points) va dans le même sens mais n'est pas significatif sur 150 questions.

**Décision** : la sélection est activée par défaut (`SELECT_TABLES=8`) pour l'interface et l'API. Elle reste sans effet sur BIRD (bases de moins de 15 tables). En darija, son effet n'a pas été mesuré (rappel des tables faible, voir plus haut).

## 9. Problèmes rencontrés et solutions

| Problème | Solution |
|---|---|
| Le plafond de tables pouvait être dépassé quand une table n'avait aucun chemin FK vers les autres | Calcul de l'ajout avant de l'appliquer ; test « plafond respecté » |
| La carte graphique (4 Go) est occupée par le LLM pendant une évaluation | Encodeur sur le processeur par défaut (`EMBEDDING_DEVICE=cpu`) |

## 10. Limites connues et prochaines étapes

- Une table oubliée rend la bonne réponse impossible : la boucle de correction peut retrouver une colonne d'une autre table (les pistes de correction utilisent le schéma complet), mais pas toujours.
- La similarité ne voit pas les valeurs : « les clients de Paris » ne désigne pas une table par son nom ; les descriptions de colonnes et les tables ponts compensent en partie.
- Une variante plus fine sélectionnerait aussi les colonnes.

## 11. Lien avec le rapport

- **Ch2 État de l'art** : schema linking et sélection du schéma dans les systèmes Text-to-SQL.
- **Ch3 Conception** : schéma 4 (sélection et ponts).
- **Ch5.2 Implémentation** : `SchemaSelector`, plus court chemin dans le graphe des FK.
- **Ch6 Évaluation** : rappel des tables par k et par langue ; ligne « + sélection du schéma » du tableau d'ablations.

Captures d'écran à faire : `ch5_selection_tables_streamlit.png` (panneau « Tables envoyées au LLM »), `ch6_rappel_selection.png` (sortie de `eval_schema_selection.py`).
