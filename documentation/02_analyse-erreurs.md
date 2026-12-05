# 02 — Analyse des erreurs de la baseline (phase 2a)

> Auteurs : Hakim Abbad El Andaloussi, Achraf El Khadrissi · Date : 2026-12-05 · Chapitres du rapport : Ch6

---

## 1. Objectif de la partie

La baseline (partie 01) répond juste à **214 questions sur 500 (42,8 %)** de BIRD mini-dev. Avant d'ajouter des améliorations, il faut savoir **pourquoi** les 286 autres échouent : chaque amélioration prévue (auto-correction, descriptions de colonnes, exemples dynamiques, sélection du schéma) vise un type d'erreur précis. Sans cette analyse, on choisirait l'ordre des améliorations au hasard.

Place dans le pipeline : aucune. C'est une étape d'**évaluation** qui lit les prédictions déjà enregistrées (`eval/results/*.jsonl`) ; elle ne relance pas le modèle et ne touche pas à la base.

## 2. Ce qui a été réalisé

- Script `eval/analyze_errors.py` : classement automatique de toutes les erreurs d'un run, indicateurs transverses, plafond de gain, export d'un échantillon à annoter.
- Résumé chiffré du run baseline : `eval/results/bird_minidev_qwen2.5-coder-7b_baseline_v1_n500_20261124-224533.errors.json`.
- **Annotation manuelle** de 30 erreurs de sens tirées au hasard (graine 0) : `eval/error_analysis/...sample30.csv`, colonne `cause`.
- Priorisation des améliorations de la phase 2 à partir de ces chiffres (section 10).

## 3. Fichiers créés ou modifiés

```
AskData/
├── eval/
│   ├── analyze_errors.py                      Classement automatique des erreurs d'un run JSONL
│   ├── error_analysis/
│   │   └── <run>.sample30.csv                 30 erreurs de sens annotées à la main
│   └── results/
│       └── <run>.errors.json                  Résumé chiffré de l'analyse (versionné)
└── documentation/
    └── 02_analyse-erreurs.md                  Ce fichier
```

## 4. Explication détaillée du fonctionnement

```mermaid
flowchart LR
    J[JSONL du run<br/>500 prédictions] --> S{statut}
    S -->|correct| OK[214 justes]
    S -->|invalid_sql / execution_error| T[94 échecs techniques<br/>classés par message d'erreur]
    S -->|ok mais résultat différent| M[192 erreurs de sens<br/>classées par forme du résultat]
    M --> A[échantillon de 30<br/>annoté à la main]
```

**Échecs techniques** (`exec_cause`) : le message d'erreur PostgreSQL est comparé à une liste d'expressions régulières (« column … does not exist » → *Colonne inexistante*, « division by zero » → *Division par zéro*…). La première qui correspond donne la cause.

**Erreurs de sens** (`result_shape`) : PostgreSQL n'a rien signalé, on compare donc la *forme* du résultat prédit à celle de la référence, grâce aux aperçus (5 premières lignes) et aux nombres de lignes enregistrés dans le JSONL :

| Forme | Règle |
|---|---|
| Résultat vide | la prédiction renvoie 0 ligne, la référence au moins 1 |
| Colonnes en trop (la bonne réponse est dedans) | plus de colonnes que la référence, et toutes les valeurs de la 1re ligne de référence apparaissent dans la 1re ligne prédite |
| Colonnes en trop / manquantes | nombre de colonnes différent, sans la règle précédente |
| Nombre de lignes différent | mêmes colonnes, nombre de lignes différent |
| Valeurs différentes | mêmes colonnes, même nombre de lignes, valeurs différentes |

```python
def result_shape(r: dict) -> str:
    if r["pred_rows"] == 0 and r["gold_rows"] > 0:
        return "pred_vide"
    ...
    if gc != pc:                                        # nombre de colonnes différent
        if pc > gc:
            return ("cols_en_trop_contient_reponse"
                    if _first_row_values(r["gold_preview"]) <= _first_row_values(r["pred_preview"])
                    else "cols_en_trop")
        return "cols_manquantes"
```

**Indicateurs transverses** : nombre de tables lues (`FROM` / `JOIN`) par la prédiction comparé à la référence, et valeurs littérales (`'IL'`, `'Illinois'`…) présentes dans la prédiction mais pas dans la référence.

**Annotation manuelle** : la forme du résultat ne dit pas *pourquoi* le SQL est faux. On a donc relu 30 erreurs de sens (question, indice `evidence`, SQL de référence, SQL prédit) et noté la cause principale de chacune.

## 5. Concepts techniques expliqués

**Analyse d'erreurs.** Étape classique en apprentissage automatique : au lieu de regarder seulement un score global, on classe les échecs pour savoir quelle amélioration aura le plus d'effet. C'est ce qui permet de justifier l'ordre des travaux.

**Échantillon aléatoire et graine.** Relire 192 erreurs à la main serait long ; on en tire 30 au hasard. La *graine* (seed) fixe le tirage : relancer le script donne le même échantillon, donc l'annotation est vérifiable.

**Plafond (upper bound).** Gain maximal qu'une correction peut apporter si elle marche parfaitement. Il évite de surestimer une amélioration avant de l'avoir mesurée.

**Chemin de jointure.** Suite de tables reliées par des clés étrangères pour aller de l'information A à l'information B. Une base peut offrir plusieurs chemins ; un seul correspond au sens de la question.

**Tri des valeurs NULL.** SQLite place les NULL en premier dans un tri croissant, PostgreSQL en dernier. Les requêtes de référence de BIRD, traduites depuis SQLite, ajoutent `NULLS FIRST` / `NULLS LAST` pour reproduire l'ordre SQLite : une prédiction PostgreSQL « naturelle » peut donc renvoyer une autre ligne sans être fausse sur le fond.

## 6. Choix techniques et alternatives écartées

| Choix | Pourquoi | Alternatives écartées |
|---|---|---|
| Classement automatique + échantillon annoté | L'automatique couvre les 286 cas mais ne voit que la forme ; l'annotation donne la cause réelle | Tout annoter à la main : trop long ; tout automatiser avec un LLM juge : moins fiable et invérifiable |
| Analyse à partir du JSONL existant | Aucun appel au modèle, résultat reproductible en une seconde | Relancer les requêtes : inutile, tout est déjà enregistré |
| Bibliothèque standard uniquement | Le script tourne partout, même sans l'environnement du projet | pandas : dépendance inutile pour ce volume |
| Expressions régulières sur le SQL (tables, littéraux) | Suffisant pour des indicateurs approximatifs | Analyse sqlglot complète : plus précise mais inutile pour un indicateur |

## 7. Comment lancer et tester

```bash
uv run python eval/analyze_errors.py eval/results/bird_minidev_qwen2.5-coder-7b_baseline_v1_n500_20261124-224533.jsonl
# avec un échantillon de 30 erreurs de sens à annoter :
uv run python eval/analyze_errors.py eval/results/<run>.jsonl --sample 30 --seed 0
```

Le même script servira à comparer chaque nouvelle version de l'agent à la baseline.

## 8. Résultats obtenus

Sortie réelle du script sur le run baseline (500 questions) :

```
Questions : 500  |  justes : 214 (42.8 %)
Échecs techniques : 94 (18.8 %)
  - Colonne inexistante                                47
  - Fonction inexistante / mauvais type d'argument     21
  - GROUP BY / agrégat mal formé                       8
  - Division par zéro                                  5
  - Colonne ambiguë                                    4
  - Syntaxe                                            3
  - Autre                                              3
  - Table inexistante / alias manquant                 2
  - Types incompatibles                                1
Erreurs de sens : 192 (38.4 %)
  - Résultat vide alors que la référence en a un                   36
  - Colonnes en trop (la bonne réponse est dedans)                 15
  - Colonnes en trop (et réponse fausse)                           15
  - Colonnes manquantes                                            6
  - Bonnes colonnes, nombre de lignes différent                    27
  - Bonnes colonnes, même nombre de lignes, valeurs différentes    93
Indicateurs sur les erreurs de sens :
  - plus de tables que la référence  : 34
  - moins de tables que la référence : 42
  - valeur littérale absente de la référence : 35
Plafond « seulement les colonnes demandées » : +15 réponses (+3.0 %)
```

(La catégorie « Fonction inexistante » regroupe ici les fonctions SQLite/MySQL inexistantes et les opérateurs appliqués au mauvais type ; la partie 01 les comptait séparément, d'où 21 au lieu de 15 + 6.)

**Annotation manuelle de 30 erreurs de sens** (cause principale) :

| Cause | Nombre | Exemple réel |
|---|---|---|
| Mauvais chemin de jointure | 6 | q407 : jointure sur `scryfallid` au lieu de `uuid` (même erreur dans q391, q480) |
| Indice `evidence` ignoré ou mal appliqué | 6 | q1281 : l'indice dit « plus la date est grande, plus la personne est jeune », le modèle prend `MIN(birthday)` |
| Colonnes en trop / ordre des colonnes | 5 | q200 : renvoie `molecule_id, label` au lieu de `molecule_id` |
| Jointures superflues | 3 | q100 : ajoute `disp` et `account`, ce qui élimine des clients |
| Référence discutable (tri des NULL) | 3 | q847 : la référence trie avec `NULLS FIRST` (comportement SQLite) |
| Mauvaise colonne choisie | 2 | q539 : `posts.ownerdisplayname` (vide) au lieu de la jointure vers `users.displayname` |
| Structure d'agrégation | 2 | q592 : `COUNT` dans un `GROUP BY` au lieu d'une sous-requête |
| Format numérique (arrondi) | 2 | q416 : `ROUND(…, 2)` alors que la question ne le demande pas |
| Logique de calcul | 1 | q219 : pourcentage calculé sur la mauvaise population |

**Lecture.**

- Les **jointures** (chemin faux ou tables en trop) sont la première cause d'erreur de sens (9 cas sur 30), confirmée par l'indicateur automatique : 34 prédictions lisent plus de tables que la référence, 42 en lisent moins.
- L'**indice `evidence`** est fourni mais pas toujours suivi (6 sur 30) : le prompt doit insister pour qu'il soit appliqué à la lettre.
- Les **colonnes en trop** sont la correction la moins chère : rien qu'en ne renvoyant que les colonnes demandées, jusqu'à **15 réponses** (+3 points) deviendraient justes.
- Les **valeurs littérales** inventées (`'IL'` au lieu de `'Illinois'`) touchent 35 erreurs de sens : le modèle ne connaît pas le contenu des colonnes.
- 3 cas sur 30 relèvent du benchmark lui-même (tri des NULL hérité de SQLite) : une partie des erreurs restantes est irréductible sans « copier » ce comportement.

## 9. Problèmes rencontrés et solutions

| Problème | Solution |
|---|---|
| Le nom du fichier de sortie était tronqué au premier point (`qwen2.5`) | Nom construit à partir de `stem` au lieu de `with_suffix` |
| La forme du résultat ne suffit pas à connaître la cause | Annotation manuelle d'un échantillon reproductible de 30 cas |
| Les aperçus du JSONL ne contiennent que 5 lignes | Les règles n'utilisent que la 1re ligne et les nombres de lignes, toujours disponibles |

## 10. Limites connues et prochaines étapes

Limites : 30 cas annotés donnent des ordres de grandeur, pas des proportions précises ; la règle « colonnes en trop » ne regarde que la première ligne (plafond approximatif) ; une erreur peut avoir plusieurs causes, on n'a retenu que la principale.

**Ordre des améliorations retenu, et pourquoi :**

| Étape | Cible (chiffres ci-dessus) | Justification |
|---|---|---|
| 2b — Auto-correction + vérification des colonnes, prompt v2 | 94 échecs techniques ; 15 colonnes en trop ; arrondis ; evidence | Le moins coûteux et le plus direct : PostgreSQL donne déjà la correction dans 47 cas, et le prompt v2 vise les colonnes en trop, l'arrondi et l'application stricte de l'indice |
| 2c — Descriptions et valeurs des colonnes | Mauvaise colonne, 35 valeurs littérales inventées, chemins de jointure | BIRD fournit des descriptions de colonnes ; les valeurs d'exemple évitent `'IL'` au lieu de `'Illinois'` |
| 2d — Exemples dynamiques (pgvector) | Structure d'agrégation, chemins de jointure | Des exemples proches montrent la bonne forme de requête |
| 2e — Sélection du schéma | Jointures superflues | Moins de tables proposées = moins de jointures inutiles ; surtout utile sur AdventureWorks (68 tables) |

## 11. Lien avec le rapport

- **Ch6 Évaluation** : section « Analyse d'erreurs de la baseline » — tableau des échecs techniques, tableau des formes d'erreur, tableau de l'annotation manuelle, et le tableau de priorisation de la section 10 qui justifie l'ordre de la phase 2.

Captures d'écran à faire (à ranger dans `docs/rapport/captures/`) :

| Fichier | Contenu |
|---|---|
| `ch6_analyse_erreurs.png` | Sortie complète de `eval/analyze_errors.py` sur le run baseline |
