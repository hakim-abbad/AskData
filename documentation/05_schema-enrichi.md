# 05 — Schéma enrichi : descriptions et valeurs réelles des colonnes (phase 2c)

> Auteurs : Hakim Abbad El Andaloussi, Achraf El Khadrissi · Date : 2026-12-05 · Chapitres du rapport : Ch3, Ch5.2, Ch6

---

## 1. Objectif de la partie

L'analyse d'erreurs (partie 02) a identifié deux erreurs de sens que ni le prompt v2 ni l'auto-correction ne peuvent corriger, car PostgreSQL ne signale rien :

- **mauvaise colonne** : le modèle choisit `posts.ownerdisplayname` (vide) au lieu de joindre `users.displayname` ;
- **valeur de filtre inventée** : `state = 'IL'` alors que la base stocke `'Illinois'` (35 erreurs de sens contiennent une valeur littérale absente de la référence).

Le schéma ne donne que des noms et des types : le modèle **devine** le sens des colonnes et le contenu des données. Cette partie ajoute au schéma envoyé au LLM, colonne par colonne :

1. une **description** quand elle apporte une information (codage d'une valeur, formule) ;
2. les **valeurs réellement stockées** dans les colonnes texte courtes.

Place dans le pipeline : étape « sélection / présentation du schéma », juste avant la génération SQL.

## 2. Ce qui a été réalisé

- Module `src/askdata/db/enrichment.py` avec trois sources :
  - **commentaires PostgreSQL** (`COMMENT ON COLUMN`), lus dans le catalogue : marche pour toute base documentée (AdventureWorks en a 359) ;
  - **fichiers de description de BIRD** (`database_description/*.csv`, un par table) ;
  - **valeurs d'exemple** lues dans la base.
- Filtres pour garder le prompt court : seuls les commentaires informatifs (codages « 1 = Approved », formules « Computed as ») sont gardés, colonnes techniques ignorées (`rowguid`, `modifieddate`).
- Rendu annoté du schéma (`render_schema(..., annotate=True)`) : une ligne `-- colonne: description ; values: ...` sous chaque table.
- **Prompt v3** (`agent_v3.md`) : prompt v2 + une règle qui explique les lignes `--` et demande d'utiliser les valeurs exactes.
- Agent v2 : option `enrich=True` ; évaluations : `--enrich` dans `run_bird.py` (descriptions BIRD + valeurs) et `run_askdata.py` (commentaires PostgreSQL + valeurs) ; CLI : `--enrich` ; l'interface Streamlit utilise le schéma enrichi.
- 3 nouveaux tests (60 au total hors base).

## 3. Fichiers créés ou modifiés

```
src/askdata/
├── db/
│   ├── enrichment.py            (nouveau) descriptions (PostgreSQL, BIRD) + valeurs d'exemple
│   └── schema.py                (modifié) Column.description / examples ; render_schema(annotate=)
├── agent/
│   ├── graph.py                 (modifié) option enrich, descriptions_dir
│   ├── __main__.py              (modifié) option --enrich
│   └── prompts/agent_v3.md      (nouveau) prompt v2 + règle 8 sur les lignes « -- »
└── ui/app.py                    (modifié) agent avec schéma enrichi
eval/run_bird.py                 (modifié) --enrich
eval/run_askdata.py              (modifié) --enrich
tests/test_enrichment.py         (nouveau) 3 tests
```

## 4. Explication détaillée du fonctionnement

```mermaid
flowchart LR
    S[extract_schema<br/>tables, colonnes, clés] --> C[add_pg_comments<br/>commentaires utiles]
    C --> B[add_bird_descriptions<br/>CSV de BIRD si fournis]
    B --> V[add_sample_values<br/>valeurs réelles]
    V --> R[render_schema annotate=True]
    R --> P[prompt agent_v3]
```

Tout est fait **une seule fois**, à la création de l'agent (0,5 s mesurée sur AdventureWorks).

### 4.1 Les trois sources

| Fonction | Source | Ce qui est gardé |
|---|---|---|
| `add_pg_comments` | `pg_description` (commentaires de colonnes) | seulement s'il contient un codage (`=`), une formule (« Computed as ») ou une unité ; les commentaires « Primary key… », « Foreign key… », « Date and time the record… » sont redondants avec les lignes PK/FK |
| `add_bird_descriptions` | `database_description/<table>.csv` (`original_column_name`, `column_description`, `value_description`) | la description si elle dit plus que le nom de la colonne, et la description des valeurs entre parenthèses ; 160 caractères au plus |
| `add_sample_values` | requête sur la base : `SELECT DISTINCT col FROM (SELECT col FROM t WHERE col IS NOT NULL LIMIT 50000)` | ≤ 10 valeurs distinctes → **toutes** (`values:`) ; sinon 3 exemples (`e.g.`) seulement pour les colonnes « nom » (name, city, title, type…) ; valeurs de plus de 40 caractères ignorées |

### 4.2 Ce que voit le modèle

Exemple réel (AdventureWorks, extrait) :

```
sales.salesorderheader (salesorderid integer PK, ..., status smallint, onlineorderflag bool, ...)
  FK: customerid -> sales.customer(customerid)
  ...
  -- status: Order current status. 1 = In process; 2 = Approved; 3 = Backordered; 4 = Rejected; 5 = Shipped; 6 = Cancelled
  -- onlineorderflag: 0 = Order placed by sales person. 1 = Order placed online by customer.
  -- totaldue: Total due from customer. Computed as Subtotal + TaxAmt + Freight.
production.product (...)
  -- makeflag: 0 = Product is purchased, 1 = Product is manufactured in-house.
  -- color: values: 'Black', 'Blue', 'Grey', 'Multi', 'Red', 'Silver', 'Silver/Black', 'White', 'Yellow'
```

Exemple réel (BIRD, `debit_card_specializing`) :

```
customers (customerid integer, segment text, currency text)
  -- customerid: identification of the customer
  -- segment: client segment ; values: 'KAM', 'LAM', 'SME'
```

### 4.3 Taille du prompt

| Schéma AdventureWorks | Caractères |
|---|---|
| Sans enrichissement | 18 138 |
| Tous les commentaires et exemples (premier essai) | 47 322 |
| Avec les filtres de 4.1 (version retenue) | 26 308 |

Le premier essai faisait presque tripler le prompt (≈ 12 000 tokens), trop pour un modèle 7B local à 16 384 tokens de contexte. Les filtres gardent les informations utiles (codages, formules, catégories) pour +45 % de taille seulement.

## 5. Concepts techniques expliqués

**Schema linking et value linking.** Relier les mots de la question aux bonnes colonnes (*schema linking*) et aux bonnes valeurs stockées (*value linking*). « Les clients de l'Illinois » doit devenir `state = 'Illinois'` : sans connaître le contenu de la colonne, le modèle ne peut que deviner.

**Commentaire de colonne PostgreSQL.** Texte libre attaché à une colonne (`COMMENT ON COLUMN t.c IS '...'`), stocké dans le catalogue `pg_description`. Beaucoup de bases d'entreprise en ont : c'est une documentation gratuite pour l'agent.

**Échantillonnage.** Pour ne pas parcourir des tables de plusieurs millions de lignes, on cherche les valeurs distinctes dans les 50 000 premières lignes seulement. Une valeur rare peut manquer : c'est pour cela que la mention dit `e.g.` (exemples) quand la liste n'est pas complète.

**Budget de contexte.** Le prompt doit tenir dans la fenêtre de contexte du modèle, et un prompt plus long est plus lent à traiter. Enrichir le schéma est donc un compromis entre information et longueur.

## 6. Choix techniques et alternatives écartées

| Choix | Pourquoi | Alternatives écartées |
|---|---|---|
| Commentaires PostgreSQL comme source générique | Fonctionne sur toute base documentée, sans fichier externe | Écrire les descriptions à la main : ne passe pas à d'autres bases |
| Filtrer les commentaires (codages, formules) | Garder le prompt sous 16 384 tokens ; les commentaires génériques n'apprennent rien | Tout garder : prompt × 2,6 |
| Toutes les valeurs si ≤ 10, sinon 3 exemples pour les colonnes « nom » | Les catégories (couleur, statut, segment) sont exactement ce qui sert dans les filtres | Exemples pour toutes les colonnes : bruit (numéros de commande, codes) |
| 50 000 premières lignes | Calcul en 0,5 s même sur les grosses tables BIRD | Toute la table : plusieurs secondes par colonne sur 800 000 lignes |
| Prompt v3 séparé | Le prompt v2 reste reproductible pour son ablation | Modifier v2 : résultats non comparables |
| Enrichissement calculé à la création de l'agent | Une fois par base, pas à chaque question | À chaque question : latence inutile |

## 7. Comment lancer et tester

```bash
uv run pytest -q tests/test_enrichment.py
uv run python -m askdata.agent "Combien de produits sont de couleur noire ?" --enrich --show-prompt

# Évaluations
uv run python eval/run_bird.py --agent graph --max-attempts 3 --enrich      # BIRD : prompt v3
uv run python eval/run_askdata.py --agent graph --enrich --langs fr en       # jeu multilingue
```

## 8. Résultats obtenus

Mesures (2026-12-05, copie d'AdventureWorks reconstruite à partir des mêmes fichiers) :

- enrichissement d'AdventureWorks : 32 commentaires gardés (sur 359), 65 colonnes avec valeurs, **0,49 s** ;
- schéma rendu : 26 308 caractères (18 138 sans enrichissement) ;
- descriptions BIRD lues : 610 colonnes sur les 799 décrites dans les 11 bases de mini-dev (les autres ne disent rien de plus que leur nom) ;
- test de bout en bout avec un faux LLM sur AdventureWorks : la requête sur `sales.salesterritory` et sa colonne `"group"` s'exécute (résultat 3) ;
- tests : 60 OK hors base, ruff OK.

Scores BIRD et jeu multilingue avec `--enrich` : **RESULTATS_A_COMPLETER**.

## 9. Problèmes rencontrés et solutions

| Problème | Solution |
|---|---|
| Prompt presque triplé avec tous les commentaires et exemples | Filtres de pertinence (4.1, 4.3) |
| Fichiers CSV de BIRD avec BOM, espaces dans les noms, encodages variables | Lecture `utf-8-sig` puis `cp1252`, noms nettoyés et comparés en minuscules |
| Valeurs longues (textes libres) inutiles dans le prompt | Valeurs de plus de 40 caractères ignorées |

## 10. Limites connues et prochaines étapes

- Les valeurs viennent d'un échantillon : une valeur rare peut manquer.
- Le schéma complet d'AdventureWorks reste long : la **sélection du schéma** (ne garder que les tables utiles à la question) est la prochaine étape, et rendra l'enrichissement encore plus utile.
- Une recherche de la valeur exacte à partir des mots de la question (« Illinois » → colonne `state`) irait plus loin que des exemples fixes.

## 11. Lien avec le rapport

- **Ch3 Conception** : enrichissement du schéma (schéma 4, tableau 4.1).
- **Ch5.2 Implémentation** : `enrichment.py`, prompt v3.
- **Ch6 Évaluation** : ligne « + schéma enrichi » du tableau d'ablations ; tableau 4.3 (taille du prompt).

Captures d'écran à faire : `ch5_prompt_enrichi.png` (sortie de `--enrich --show-prompt`, extrait avec les lignes `--`).
