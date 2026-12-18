# 04 — Jeu d'évaluation multilingue FR / EN / darija

> Auteurs : Hakim Abbad El Andaloussi, Achraf El Khadrissi · Date : 2026-12-05 · Chapitres du rapport : Ch4, Ch6

---

## 1. Objectif de la partie

Les benchmarks Spider et BIRD sont **en anglais uniquement**. Ils ne disent rien de la capacité de l'agent à comprendre une question en français ou en darija, qui est pourtant la promesse d'AskData. Cette partie construit le **jeu d'évaluation propre au projet** : 150 questions métier sur la base de démonstration AdventureWorks, chacune écrite en **4 versions parallèles** (français, anglais, darija en alphabet arabe, darija en lettres latines), avec **une seule requête SQL de référence** commune aux 4 versions.

Grâce à ce parallélisme, l'écart de score entre deux langues ne peut venir que de la langue : c'est la contribution originale du projet (chapitre 4 du rapport). Place dans le pipeline : aucune, c'est un outil d'évaluation, comme BIRD.

## 2. Ce qui a été réalisé

- **150 questions** × 4 langues = 600 formulations, dans `data/eval/askdata_multilingue_v1.json`.
- **150 requêtes SQL de référence**, toutes exécutées et contrôlées : passage du validateur, exécution sans erreur, nombre de lignes enregistré (`expected_rows`), absence d'ex aequo pour les questions « les N premiers ».
- Script de vérification `eval/check_eval_set.py` (contrôle du jeu sur n'importe quelle copie de la base).
- Script d'évaluation `eval/run_askdata.py` : execution accuracy **par langue**, par difficulté, JSONL, MLflow (expérience `askdata-multilingue`).
- Correction du rendu du schéma : les noms qui sont des **mots réservés** PostgreSQL (`group`, `primary`) sont désormais entre guillemets dans le prompt.
- Les dossiers vides `data/eval/fr`, `en`, `darija` prévus en phase 0 sont remplacés par ce fichier unique (une question = un objet avec ses 4 versions).

## 3. Fichiers créés ou modifiés

```
data/eval/
└── askdata_multilingue_v1.json      (nouveau) 150 questions × 4 langues + SQL de référence
eval/
├── check_eval_set.py                (nouveau) vérifie le jeu sur la base adventureworks
└── run_askdata.py                   (nouveau) évalue l'agent langue par langue
src/askdata/db/schema.py             (modifié) mots réservés entre guillemets dans le schéma rendu
tests/test_schema.py                 (modifié) test des mots réservés
```

## 4. Explication détaillée du fonctionnement

### 4.1 Format d'une question

```json
{
  "id": "aw001",
  "difficulty": "simple",
  "domain": "ventes",
  "question": {
    "fr": "Combien de commandes ont été passées en 2024 ?",
    "en": "How many orders were placed in 2024?",
    "darija_ar": "شحال من كوموند تدارت ف 2024؟",
    "darija_latn": "ch7al mn commande tdart f 2024?"
  },
  "sql": "SELECT COUNT(*) FROM sales.salesorderheader WHERE EXTRACT(YEAR FROM orderdate) = 2024",
  "expected_rows": 1
}
```

### 4.2 Composition

| Difficulté | Nombre | Ce qu'elle demande |
|---|---|---|
| simple | 47 | une table, un filtre ou une agrégation |
| moderate | 65 | une ou deux jointures, `GROUP BY`, tri |
| challenging | 38 | sous-requêtes, `HAVING`, fonctions de fenêtre (`RANK`, somme cumulée), pourcentages, plusieurs jointures |

| Domaine | Nombre | Domaine | Nombre |
|---|---|---|---|
| ventes | 37 | personnes | 8 |
| produits | 31 | géographie | 8 |
| RH | 17 | fabrication | 5 |
| clients | 16 | stock, paiement, promotions | 4 chacun |
| achats | 14 | fiscalité | 2 |

102 questions attendent une seule ligne de résultat (un nombre, un nom), 48 une liste ou un tableau.

### 4.3 Méthode de construction (et pourquoi elle rend le jeu fiable)

```mermaid
flowchart LR
    E[Exploration des données<br/>valeurs réelles, années, noms] --> Q[Question FR<br/>+ SQL de référence]
    Q --> X[Exécution sur une copie<br/>d'AdventureWorks]
    X -->|erreur, résultat vide,<br/>ex aequo| Q
    X --> T[Traductions EN,<br/>darija arabe, darija latin]
    T --> J[JSON + expected_rows]
    J --> C[check_eval_set.py<br/>sur la base du projet]
```

1. **Exploration des données** : les questions s'appuient sur les valeurs réellement présentes. Par exemple, les commandes vont de mai 2022 à juin 2025 dans cette version d'AdventureWorks, les 10 territoires ont des noms connus, il y a 4 catégories de produits.
2. **Écriture et exécution** de chaque requête de référence. Toute requête en erreur, au résultat vide ou à la réponse dégénérée (0) a été réécrite. Quatre questions de départ ont ainsi été remplacées (par exemple « commandes expédiées en retard » : 0 dans les données).
3. **Contrôle des ex aequo** : pour chaque requête « les N premiers » (`ORDER BY … LIMIT N`), on vérifie que la N-ième et la (N+1)-ième valeur sont différentes. Sinon, deux réponses également justes existeraient et l'évaluation serait injuste. Trois questions ont été reformulées pour cette raison (par exemple « les postes les plus fréquents, ex aequo compris »).
4. **Traductions** : anglais, darija en alphabet arabe, darija en arabizi (lettres latines avec les chiffres 3 = ع, 7 = ح, 9 = ق). On garde le vocabulaire réellement utilisé au Maroc en entreprise, y compris les mots empruntés au français (« كوموند / commande », « client », « catégorie »).
5. **Vérification finale** : `check_eval_set.py` rejoue tout le jeu.

### 4.4 Évaluation (`eval/run_askdata.py`)

Pour chaque question et chaque langue demandée, l'agent reçoit la formulation dans cette langue. La requête de référence est exécutée **une seule fois** par question (cache), et le résultat est comparé exactement comme pour BIRD (`run_bird.results_match` : ensembles de lignes, arrondi à 4 décimales). Les métriques sont calculées **par langue** avec la même fonction que BIRD (`run_bird.compute_metrics`), ce qui rend les deux évaluations comparables.

## 5. Concepts techniques expliqués

**Jeu parallèle.** Les mêmes questions dans plusieurs langues, avec la même réponse attendue. C'est la seule façon de mesurer l'effet de la langue seule : avec des questions différentes par langue, on mesurerait aussi la difficulté des questions.

**Darija et arabizi.** La darija est l'arabe dialectal marocain. À l'écrit, elle s'écrit soit en alphabet arabe, soit en lettres latines avec des chiffres pour les sons absents du français (*arabizi* : « ch7al » = « combien »). Les deux écritures coexistent sur les téléphones et dans les messageries : l'agent doit comprendre les deux.

**Ex aequo.** Deux éléments à égalité au rang N d'un classement. Une question « donne les 3 premiers » n'a alors pas de réponse unique.

**Requête de référence (gold).** La requête considérée comme juste. L'agent n'a pas à l'écrire à l'identique : seul le **résultat** compte (execution accuracy).

## 6. Choix techniques et alternatives écartées

| Choix | Pourquoi | Alternatives écartées |
|---|---|---|
| Un fichier JSON unique, une question = 4 versions | Garantit le parallélisme : impossible d'avoir une version sans les autres | Un fichier par langue (prévu en phase 0) : risque de désalignement entre fichiers |
| AdventureWorks comme base | Base d'entreprise réaliste déjà chargée, 5 domaines métier | Base sectorielle inventée : temps de construction, données moins crédibles |
| Requêtes vérifiées par exécution, pas seulement relues | Une requête « qui a l'air juste » peut renvoyer un résultat vide ou dégénéré | Relecture seule : erreurs invisibles |
| Nombre de lignes attendu stocké | Détecte immédiatement une base différente ou une requête modifiée | Stocker tout le résultat : fichier lourd, et les valeurs exactes sont recalculées à chaque évaluation |
| Darija dans les deux écritures | Usage réel au Maroc | Une seule écriture : ne représente qu'une partie des utilisateurs |
| Mots réservés entre guillemets dans le schéma | La colonne `group` de `sales.salesterritory` écrite sans guillemets donne une erreur de syntaxe | Laisser le LLM s'en rendre compte : erreur évitable |

## 7. Comment lancer et tester

```bash
# Vérifier le jeu sur la base du projet (attendu : « [ok] aucun problème »)
uv run python eval/check_eval_set.py

# Essai rapide : 10 questions en français
uv run python eval/run_askdata.py --agent graph --langs fr --limit 10

# Évaluation complète, en deux runs (≈ 1 à 2 h chacun selon la machine)
uv run python eval/run_askdata.py --agent graph --langs fr en
uv run python eval/run_askdata.py --agent graph --langs darija_ar darija_latn

# Reprendre un run interrompu
uv run python eval/run_askdata.py --resume eval/results/<fichier>.jsonl --langs fr en
```

## 8. Résultats obtenus

Construction et contrôle du jeu (exécutés le 2026-12-05) :

- 150 questions, 4 versions chacune, aucun identifiant en double ;
- les 150 requêtes de référence passent le validateur et s'exécutent sans erreur ; `check_eval_set.py` → `aucun problème` ;
- répartition : 47 simples, 65 moyennes, 38 difficiles ; 12 domaines.

Contrôle effectué sur une copie d'AdventureWorks reconstruite à partir des **mêmes fichiers sources** que la base du projet (mêmes comptes : 68 tables, 31 465 commandes, 121 317 lignes de commande, 19 820 clients). À relancer sur la base du projet avec `check_eval_set.py` (section 7).

### Scores de l'agent en français et en anglais

Run du 10 décembre 2026 : agent v2 à 3 essais avec schéma enrichi (prompt `agent_v3`, `--enrich`), qwen2.5-coder:7b, 150 questions × 2 langues (`eval/results/askdata_qwen2.5-coder-7b_agent_v3-a3-enr_fr-en_n150_20261210-122301.summary.json`).

| | EX global | simples (47) | moyennes (65) | difficiles (38) | SQL exécutable | tentatives moyennes | corrigées et justes |
|---|---|---|---|---|---|---|---|
| **Français** | **60,0 %** | 93,6 % | 56,9 % | 23,7 % | 85,3 % | 1,39 | 7 / 36 |
| **Anglais** | **66,0 %** | 91,5 % | 63,1 % | 39,5 % | 86,7 % | 1,36 | 8 / 32 |
| Ensemble (300) | 63,0 % | 92,6 % | 60,0 % | 31,6 % | 86,0 % | 1,38 | 15 / 68 |

Comparaison question par question (même requête de référence dans les deux langues) :

| Résultat | Questions |
|---|---|
| Juste en français **et** en anglais | 83 |
| Juste seulement en anglais | 16 |
| Juste seulement en français | 7 |
| Fausse dans les deux langues | 44 |

Lecture :

- L'écart de **6 points** en faveur de l'anglais vient presque entièrement des questions **difficiles** (39,5 % contre 23,7 %) ; sur les questions simples, les deux langues font plus de 90 %. Le modèle et les noms de colonnes d'AdventureWorks sont en anglais : en français, le modèle doit en plus faire le lien « chiffre d'affaires » → `subtotal`/`totaldue`, « vendeur » → `salesperson`.
- 44 questions échouent dans les deux langues : ce sont des difficultés de SQL ou de schéma, pas de langue.
- Par domaine (deux langues confondues) : fiscalité 4/4, fabrication 9/10, personnes 12/16 ; les plus faibles sont **clients 15/32** (confusion entre `sales.customer`, `person.person` et `sales.store`) et promotions / stock (4/8).
- Erreurs d'exécution restantes les plus fréquentes : `EXTRACT` sur une colonne numérique, colonnes inventées (`s.quantity`, `c.salespersonid`), table d'historique mal nommée.
- Chaque appel au LLM envoie environ **7 070 tokens** de prompt (schéma complet enrichi d'AdventureWorks), contre environ 2 600 sur BIRD : c'est l'argument principal pour la sélection du schéma.

Il n'y a pas de run sans enrichissement sur ce jeu : l'effet de l'enrichissement est mesuré sur BIRD (partie 05).

### Scores de l'agent en darija

Run du 15 décembre 2026, **même configuration** que le français et l'anglais (agent v2 à 3 essais, prompt `agent_v3`, `--enrich`, qwen2.5-coder:7b), 150 questions × 2 écritures (`eval/results/askdata_qwen2.5-coder-7b_agent_v3-a3-enr_darija_ar-darija_latn_n150_20261215-164556.summary.json`).

| | EX global | simples (47) | moyennes (65) | difficiles (38) | SQL exécutable | tentatives moyennes | latence médiane |
|---|---|---|---|---|---|---|---|
| Français (rappel) | 60,0 % | 93,6 % | 56,9 % | 23,7 % | 85,3 % | 1,39 | |
| Anglais (rappel) | 66,0 % | 91,5 % | 63,1 % | 39,5 % | 86,7 % | 1,36 | |
| **Darija (alphabet arabe)** | **19,3 %** (29) | 36,2 % | 16,9 % | 2,6 % | 85,3 % | 1,42 | 8,6 s |
| **Darija (lettres latines)** | **6,7 %** (10) | 12,8 % | 6,2 % | 0,0 % | 84,0 % | 1,56 | 8,8 s |

Lecture :

- La chute est **due à la langue seule** : même base, mêmes requêtes de référence, même agent. Sur les 83 questions justes en français **et** en anglais, la darija arabe n'en réussit que 25 et la darija latine 9.
- Les requêtes produites **s'exécutent** presque aussi souvent qu'en français (85 %) : le problème n'est pas le SQL mais la **compréhension de la question**. Les erreurs sont surtout des requêtes valides qui répondent à une autre question (43 en arabe et 58 en latin renvoient la bonne forme mais de mauvaises valeurs ; 21 et 36 n'ont pas les bonnes colonnes).
- Exemples réels (questions simples justes en français et en anglais) :
  - « ch7al howa lmajmou3 dyal lflous li khassha tkhlles 3la ga3 lcommandes? » (montant total dû) → `COUNT(*) ... WHERE status = 5` : « l'argent à payer » n'est pas compris ;
  - « إمتى تدارت أول كوموند؟ » (date de la première commande) → `MIN(transactiondate) FROM production.transactionhistory` : « كوموند » n'est pas relié à `salesorderheader` ;
  - « ch7al mn commande tkhllsat b lcarta lbankiya? » (commandes payées par carte) → requête sur `shoppingcartitem` ; la même question **en alphabet arabe** est juste.
- L'alphabet arabe est **trois fois mieux compris** que l'arabizi : le modèle a vu de l'arabe (surtout standard) pendant son entraînement, presque pas de darija en lettres latines avec des chiffres.
- Une seule question (aw121) est juste en darija arabe et fausse en français et en anglais.

Piste d'amélioration étudiée ensuite : traduire d'abord la question en darija vers l'anglais (« langue pivot »), puis appliquer l'agent habituel. Elle est implémentée (partie 09, option `--translate`) mais **n'a pas été évaluée** (décision du 2026-12-18, avant le gel du code).

Remarque : la durée enregistrée dans le résumé (889 s) ne couvre que la dernière session, le run ayant été interrompu puis repris avec `--resume`.

## 9. Problèmes rencontrés et solutions

| Problème | Solution |
|---|---|
| Questions sans intérêt car toujours 0 dans les données (commandes en retard, commentaires de commande, clients présents les 4 années, produits vendus au-dessus du prix catalogue) | Remplacées par des questions aux résultats non nuls, vérifiés |
| Ex aequo dans des « top N » (commande la plus longue, poste le plus fréquent, client au plus grand nombre de commandes) | Reformulées : valeur maximale, « ex aequo compris », ou critère unique (montant dépensé) |
| La colonne `group` (mot réservé) apparaissait sans guillemets dans le schéma envoyé au LLM | `quote_ident` met désormais entre guillemets les mots réservés de PostgreSQL ; test ajouté |
| Copie de contrôle sans les extensions `uuid-ossp`, `tablefunc` ni le support XML | Colonnes XML chargées en texte et vues XML ignorées ; aucune question n'utilise ces colonnes ni ces vues |

## 10. Limites connues et prochaines étapes

- Les questions ont été rédigées par l'équipe du projet : elles peuvent être plus « propres » que de vraies questions d'utilisateurs (fautes, abréviations, mélange de langues).
- La **darija écrite n'est pas standardisée** : les deux membres du binôme, locuteurs natifs, doivent relire les 300 formulations en darija et corriger les tournures peu naturelles (le format JSON permet de le faire sans toucher au SQL).
- Une seule base (AdventureWorks) : une deuxième base sectorielle est prévue pour la démonstration multi-secteurs.
- L'écart français / anglais (6 points, 16 points sur les questions difficiles) est une piste : tester une reformulation de la question en anglais avant la génération SQL.
- Prochaines étapes : évaluation de la darija (reportée), puis comparer « génération directe » et « traduction préalable » pour la darija (expérience prévue au cahier des charges).

## 11. Lien avec le rapport

- **Ch4 Données** : construction du jeu (4.3), format (4.1), composition (4.2), choix (section 6). C'est la contribution originale du projet.
- **Ch6 Évaluation** : tableau des scores par langue et par difficulté, écart français / anglais / darija.

Captures d'écran à faire (à ranger dans `docs/rapport/captures/`) :

| Fichier | Contenu |
|---|---|
| `ch4_jeu_multilingue_exemple.png` | Une question avec ses 4 versions et son SQL (extrait du JSON) |
| `ch4_check_eval_set.png` | Sortie de `eval/check_eval_set.py` (« aucun problème ») |
| `ch6_scores_par_langue.png` | Tableau final de `eval/run_askdata.py` |
