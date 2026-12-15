# 07 — Exemples dynamiques (few-shot avec pgvector)

> Auteurs : Hakim Abbad El Andaloussi, Achraf El Khadrissi · Date : 2026-12-11 · Chapitres du rapport : Ch2, Ch3, Ch5.2, Ch6

---

## 1. Objectif de la partie

Après l'auto-correction (partie 03) et le schéma enrichi (partie 05), il reste **217 erreurs de sens** sur BIRD : la requête s'exécute mais répond à côté (mauvaise jointure, mauvaise agrégation, colonnes en trop, confusion entre colonnes voisines). La boucle de correction ne les voit pas, car PostgreSQL ne renvoie aucune erreur.

Idée : montrer au modèle, avant chaque question, **quelques exemples résolus de questions qui se ressemblent** (« combien de X par Y » → `GROUP BY` ; « ceux qui ont plus de N » → `HAVING`). Le modèle copie alors la bonne *forme* de requête. Les exemples changent à chaque question : ce sont des **exemples dynamiques** (dynamic few-shot), choisis par recherche de similarité dans une banque stockée dans PostgreSQL avec **pgvector**.

Place dans le pipeline : étape « génération SQL + exemples dynamiques » du cahier des charges, juste avant l'appel au LLM.

## 2. Ce qui a été réalisé

- Banque d'exemples : **8 604 paires question → SQL PostgreSQL** issues de Spider train (8 659 questions, 55 doublons retirés), encodées en vecteurs de dimension 384 et stockées dans la base `askdata_rag` avec un index **HNSW** (distance cosinus).
- Modèle d'embeddings **multilingue** `intfloat/multilingual-e5-small` : une question en français ou en darija retrouve des exemples écrits en anglais.
- `ExampleRetriever` : recherche des k exemples les plus proches, avec le rôle lecteur.
- Prompt **agent_v4** = v3 + bloc d'exemples + règle 10 (« reprendre la structure, jamais les noms de tables »).
- Option `--examples N` dans la CLI, `eval/run_bird.py` et `eval/run_askdata.py` ; l'interface Streamlit utilise 3 exemples si la banque existe et affiche les exemples utilisés.
- **Correction d'un piège de conversion** Spider → PostgreSQL qui touchait un tiers des requêtes (chaînes entre guillemets doubles), avec effet aussi sur le jeu de fine-tuning (partie 06), regénéré.
- 6 tests automatiques (66 tests au total, sans base ni LLM).

## 3. Fichiers créés ou modifiés

```
src/askdata/rag/
├── __init__.py            (nouveau) exporte Example, ExampleRetriever, format_examples
├── embeddings.py          (nouveau) Embedder : questions -> vecteurs normalisés (sentence-transformers)
├── spider.py              (nouveau) lecture de Spider train + conversion SQLite -> PostgreSQL (sqlglot)
└── examples.py            (nouveau) ExampleRetriever (recherche pgvector) et mise en forme du bloc d'exemples
src/askdata/agent/
├── graph.py               (modifié) paramètres examples / n_examples, build_messages avec exemples
├── models.py              (modifié) AgentResult.examples : exemples réellement ajoutés au prompt
├── __main__.py            (modifié) option --examples
└── prompts/agent_v4.md    (nouveau) prompt v3 + règle 10 + {examples_block}
src/askdata/config.py      (modifié) RAG_DB, EMBEDDING_MODEL, N_EXAMPLES
src/askdata/ui/app.py      (modifié) exemples dynamiques si la banque existe, panneau « Exemples similaires »
scripts/build_example_bank.py   (nouveau) construit la banque (base, extension, table, index, droits, vérification)
eval/run_bird.py, eval/run_askdata.py   (modifiés) option --examples, métrique examples_mean, MLflow
training/prepare_dataset.py     (modifié) utilise la conversion corrigée de rag/spider.py
tests/test_examples.py     (nouveau) 6 tests
.env.example               (modifié) trois nouvelles variables (valeurs par défaut correctes)
```

## 4. Explication détaillée du fonctionnement

```mermaid
flowchart LR
    subgraph Construction [Une seule fois : scripts/build_example_bank.py]
      S[Spider train<br/>8 659 questions] --> C[sqlglot<br/>SQLite -> PostgreSQL]
      C --> E1[multilingual-e5-small<br/>vecteurs 384 dim.]
      E1 --> T[(askdata_rag.examples<br/>index HNSW cosinus)]
    end
    subgraph Question [À chaque question]
      Q[Question FR / EN / darija] --> E2[même modèle<br/>vecteur de la question]
      E2 --> K[3 plus proches<br/>ORDER BY embedding <=> q]
      T --> K
      K --> P[prompt agent_v4<br/>schéma + exemples + question]
      P --> L[LLM -> SQL -> validation -> exécution -> correction]
    end
```

### 4.1 La banque (`scripts/build_example_bank.py`)

1. Lecture de Spider train et conversion de chaque requête en PostgreSQL (`rag/spider.py`) ; doublons de questions retirés.
2. Encodage des questions par lots de 64 (préfixe `query: `, recommandé pour les modèles E5).
3. Base `askdata_rag` créée par `askdata_admin` ; l'extension `vector` est créée par l'admin si PostgreSQL l'y autorise, sinon par le super-utilisateur du conteneur (`docker exec`, comme lors de l'initialisation).
4. Tables :

```sql
CREATE TABLE examples (
  id serial PRIMARY KEY, question text, sql text, db_id text, source text,
  embedding vector(384));
CREATE INDEX examples_embedding_hnsw ON examples USING hnsw (embedding vector_cosine_ops);
CREATE TABLE bank_info (key text PRIMARY KEY, value text);  -- modèle, dimension, taille, date
```

5. Droits : `askdata_reader` reçoit `CONNECT` et `SELECT` sur ces deux tables, rien d'autre (une écriture est refusée : « permission denied », vérifié).
6. Vérification : trois recherches (français, anglais, darija) avec le rôle lecteur.

### 4.2 La recherche (`ExampleRetriever.search`)

```python
vec = self.embedder.encode([question])[0]          # vecteur normalisé de la question
rows = self.conn.execute(
    "SELECT question, sql, db_id, source, embedding <=> %s AS d "
    "FROM examples ORDER BY embedding <=> %s LIMIT %s",   # <=> : distance cosinus (pgvector)
    (vec, vec, k)).fetchall()
```

Entrée : la question et k. Sortie : k objets `Example` (question, SQL, base Spider, distance). Au démarrage, le récupérateur lit `bank_info` et **refuse** de fonctionner si la banque a été encodée avec un autre modèle que celui configuré (des vecteurs de deux modèles différents ne sont pas comparables).

### 4.3 Le prompt agent_v4

Le bloc est inséré entre le schéma (et l'indice BIRD) et la question :

```
Examples of questions and their SQL on OTHER databases (use them only as patterns for
the query structure; their tables and columns do not exist here):

Example 1
Question: Show the name of track and the number of races in each track.
SQL: SELECT t2.name, COUNT(*) FROM race AS t1 JOIN track AS t2 ON ... GROUP BY ...
...
Question: Combien d'employés travaillent dans chaque département ?
```

Règle 10 ajoutée : réutiliser la structure (jointures, regroupements, sous-requêtes, tri), mais prendre **toutes** les tables, colonnes et valeurs dans le schéma. Les exemples sont recherchés une seule fois par question ; ils restent dans la conversation pendant les corrections.

Si la banque est indisponible au moment d'une question, l'agent continue **sans exemples** (l'interface ne doit pas tomber) ; le résultat garde la liste des exemples réellement utilisés (`AgentResult.examples`), et l'évaluation calcule `examples_mean` pour détecter ce cas.

### 4.4 Le piège des guillemets doubles

Spider écrit ses chaînes entre guillemets doubles : `WHERE state = "AZ"`. SQLite l'accepte, mais en PostgreSQL `"AZ"` est un **nom de colonne**. sqlglot traduisait fidèlement en `state = "AZ"` : la requête aurait échoué (« column AZ does not exist »). **2 848 requêtes sur 8 659** (33 %) étaient concernées. Correction dans `to_postgres` :

```python
if isinstance(node, exp.Column) and not node.table and node.this.quoted:
    return exp.Literal.string(node.name)          # "AZ" -> 'AZ'
```

Vérifié sur tout Spider train : 0 requête non convertie, plus aucune comparaison avec une chaîne entre guillemets doubles. Ce même code produit le jeu d'entraînement du fine-tuning : **le jeu de la partie 06 a été regénéré** (sinon le modèle aurait appris à écrire des chaînes entre guillemets doubles, une erreur en PostgreSQL).

## 5. Concepts techniques expliqués

**Few-shot prompting.** Donner au modèle quelques exemples résolus dans le prompt pour qu'il imite la démarche. *Dynamique* : les exemples sont choisis pour chaque question, au lieu d'être toujours les mêmes.

**Embedding (plongement).** Un vecteur de nombres (ici 384) qui représente le sens d'une phrase : deux phrases de sens proche ont des vecteurs proches. Un modèle **multilingue** place une phrase et sa traduction au même endroit.

**Similarité cosinus.** Mesure de l'angle entre deux vecteurs : 0 = même direction (sens proche), 1 = sans rapport. Les vecteurs étant normalisés, c'est l'opérateur `<=>` de pgvector.

**pgvector et index HNSW.** pgvector ajoute à PostgreSQL le type `vector` et les opérateurs de distance. HNSW (*Hierarchical Navigable Small World*) est un index qui trouve les plus proches voisins sans comparer la question à toute la table : la recherche reste en quelques millisecondes même avec des millions de vecteurs.

**RAG (Retrieval-Augmented Generation).** Chercher de l'information utile avant de générer. Ici on cherche des exemples ; la partie suivante cherchera les tables utiles (sélection du schéma).

**Fuite de données.** Mettre dans la banque des questions des jeux d'évaluation (BIRD, notre jeu multilingue) donnerait au modèle les réponses : le score serait faux. La banque ne contient que Spider train.

## 6. Choix techniques et alternatives écartées

| Choix | Pourquoi | Alternatives écartées |
|---|---|---|
| Spider train comme banque | 8 604 paires variées, aucun lien avec les jeux d'évaluation | BIRD train : plusieurs Go à télécharger ; BIRD dev : mini-dev en est extrait (fuite) ; questions AdventureWorks écrites par nous : fuite vers notre jeu d'évaluation |
| Similarité des **questions** | simple, rapide, efficace dans la littérature (sélection d'exemples par similarité de question) | similarité du squelette SQL (demande une première génération, donc un appel LLM de plus) |
| `multilingual-e5-small` | multilingue (français, arabe), petit (≈ 470 Mo, sous la limite de 500 Mo du projet), tourne sur CPU | `nomic-embed-text` (anglais surtout) ; `bge-m3` (meilleur mais ≈ 2,3 Go) |
| pgvector dans une base dédiée `askdata_rag` | stack du cahier des charges ; les tables de la banque ne se mélangent pas au schéma métier montré au LLM | table dans `adventureworks` (le schéma extrait l'aurait montrée au LLM) ; FAISS / Chroma (un service de plus) |
| 3 exemples | assez pour montrer une forme, sans trop allonger le prompt (le schéma d'AdventureWorks fait déjà ≈ 7 000 tokens) | 5 ou plus : à mesurer si le temps le permet |
| Paires question + SQL, sans le schéma de leur base | prompt court | inclure le schéma de chaque exemple : ×2 à ×4 de tokens |

## 7. Comment lancer et tester

```bash
# 1. Construire la banque (une fois ; 1er usage : téléchargement du modèle ≈ 470 Mo)
uv run python scripts/build_example_bank.py
#   sortie attendue : 8 604 exemples, index HNSW, droits du lecteur, 3 recherches de contrôle

# 2. Une question avec exemples (voir le prompt complet)
uv run python -m askdata.agent "Combien d'employés travaillent dans chaque département ?" --enrich --examples 3 --show-prompt

# 3. Évaluations (≈ 1 h 30 chacune)
uv run python eval/run_bird.py --agent graph --max-attempts 3 --enrich --examples 3
uv run python eval/run_askdata.py --agent graph --enrich --examples 3 --langs fr en

# Tests
uv run pytest -q tests/test_examples.py
```

Dans l'interface Streamlit, le panneau « Exemples similaires ajoutés au prompt » montre les exemples choisis et leur distance.

## 8. Résultats obtenus

Mesuré pendant le développement (2026-12-11) :

- Spider train : 8 659 questions lues, 55 doublons retirés, **0 requête non convertible** → 8 604 exemples.
- Piège des guillemets doubles : 2 848 requêtes concernées (33 %), toutes corrigées ; jeu de fine-tuning regénéré (8 227 entraînement / 432 validation).
- Chaîne complète testée sur un PostgreSQL 16 avec pgvector 0.6.2 et un encodeur de test (sans le vrai modèle) : création de la base et de la table, 800 vecteurs insérés, index HNSW créé, droits appliqués, recherche avec le rôle lecteur en 1 à 2 ms, écriture refusée au lecteur.
- Tests : 66 réussis, 4 ignorés (ils demandent la base), ruff OK.

Banque construite sur le PC de développement le 2026-12-15 avec le vrai modèle `multilingual-e5-small`. Les trois recherches de contrôle affichées à la fin du script (d = distance cosinus, plus petit = plus proche) :

| Question de contrôle | Durée | 3 exemples les plus proches |
|---|---|---|
| « Quels sont les 5 produits les plus vendus ? » | 3 816 ms | d=0,107 *Find the name of the most expensive product.* · d=0,108 *What are the name and ID of the product bought the most.* · d=0,114 *Tell me the name of the most pricy product.* |
| « How many employees work in each department? » | 49 ms | d=0,023 *What are the department names and how many employees work in each of them?* · d=0,050 *Which department has the largest number of employees?* · d=0,060 *What are the names of departments that have at least one employee.* |
| « شحال من كليان عندنا ف كل بلاد؟ » | 42 ms | d=0,217 *Show all countries and the number of people from each country.* · d=0,217 *Count the number of countries.* · d=0,217 *Find the name of all the cities and states.* |

Lecture :
- **Anglais** : correspondance presque parfaite (d=0,023, même structure « compter par département »).
- **Français** : la recherche fonctionne d'une langue à l'autre (question française, banque anglaise). Le bon exemple (« bought the most ») est 2e ; le 1er confond « vendus » et « cher », mais la structure (classement de produits, `ORDER BY ... LIMIT`) reste utile.
- **Darija** : distances nettement plus grandes (0,217) ; le 1er exemple a la bonne structure (compter par pays), les deux autres sont faibles. Le modèle connaît peu la darija et la banque est uniquement en anglais : c'est la langue où les exemples aident le moins.
- **Durée** : le premier appel (3,8 s) charge le modèle ; ensuite une recherche prend environ 45 ms (encodage + recherche HNSW), négligeable devant la génération SQL.

### Score BIRD mini-dev avec 3 exemples (2026-12-15)

Commande : `uv run python eval/run_bird.py --agent graph --enrich --examples 3` (prompt v4, 3 essais), comparée au meilleur run précédent (prompt v3, schéma enrichi, sans exemples). Run MLflow `eb36b2c1f0924489869e2e2438cecc2a`, durée totale 1 h 47.

| | Sans exemples (v3) | Avec 3 exemples (v4) |
|---|---|---|
| **EX global (500)** | **50,6 %** | **49,0 %** |
| simple (148) | 62,2 % | 58,1 % |
| moderate (250) | 49,2 % | 48,8 % |
| challenging (102) | 37,3 % | 36,3 % |
| erreurs d'exécution | 29 | 37 |
| tokens du prompt (moyenne) | 3 356 | 3 845 |
| temps par question (moyenne / médiane) | 11,0 s / 7,5 s | 12,8 s / 8,4 s |

Comparaison question par question (498 questions distinctes) : **28 gagnées, 36 perdues** (252 → 244 justes). L'écart (−1,6 point) n'est pas statistiquement significatif (test du signe sur les 64 questions qui changent : p ≈ 0,4), mais il n'y a **aucun gain** et chaque question coûte environ 1,8 s et 490 tokens de plus.

Cas réels de questions perdues :
- « Membres ayant grandi dans l'État de l'Illinois » : sans exemples `state = 'Illinois'` (juste) ; avec exemples `state = 'IL'` (aucune ligne).
- « Combien de villes dans Orange County, Virginie ? » : les trois exemples parlaient de compter des comtés ; le modèle a écrit `city = 'Orange County'` au lieu de `county = 'Orange County'`.
- « Les PME paient-elles plus en couronnes qu'en euros ? » : guidé par un exemple sur des factures, le modèle est passé par la table des transactions au lieu de compter les clients.

**Décision : les exemples dynamiques sont désactivés par défaut** (`N_EXAMPLES=0`). Le code, la banque et l'option `--examples` restent disponibles. C'est un **résultat négatif** assumé : l'idée était raisonnable, elle a été mesurée et écartée.

Le jeu multilingue n'a pas été relancé avec les exemples (une heure de calcul pour une conclusion très probablement identique ; la priorité est l'évaluation de la darija).

## 9. Problèmes rencontrés et solutions

| Problème | Solution |
|---|---|
| Chaînes Spider entre guillemets doubles traduites en noms de colonnes PostgreSQL (33 % des requêtes) | Transformation dans `to_postgres` ; test ajouté ; jeu de fine-tuning regénéré |
| L'admin ne peut pas toujours créer l'extension `vector` (selon la version, réservée au super-utilisateur) | Essai par l'admin, sinon `docker exec` avec le super-utilisateur du conteneur |
| Vecteurs d'un modèle comparés à ceux d'un autre (erreur silencieuse) | Table `bank_info` et contrôle au démarrage du récupérateur |
| Banque indisponible pendant une démonstration | L'agent continue sans exemples ; l'évaluation mesure `examples_mean` |

## 10. Limites connues et prochaines étapes

- Les exemples viennent de bases Spider (autres bases, SQL plus simple) : sur BIRD ils n'aident pas (49,0 % contre 50,6 %). Le modèle copie des valeurs ou des structures d'une autre base ; et BIRD fournit déjà un indice par question (« evidence »), plus utile qu'un exemple étranger.
- Pistes non testées : des exemples tirés de la **même** base que la question (par exemple une petite banque écrite sur AdventureWorks), ou le masquage des noms propres et des valeurs avant l'encodage.
- La similarité porte sur les mots de la question : deux questions de même structure sur des sujets différents peuvent être jugées éloignées. Une variante consiste à masquer les noms propres et les valeurs avant l'encodage.
- Le premier appel charge le modèle d'embeddings (quelques secondes).
- Prochaine étape : **sélection du schéma** (ne garder que les tables utiles), qui réutilisera le même modèle d'embeddings et pgvector.

## 11. Lien avec le rapport

- **Ch2 État de l'art** : few-shot dynamique en Text-to-SQL, RAG.
- **Ch3 Conception** : schéma 4 (construction de la banque et recherche), base `askdata_rag` et ses droits.
- **Ch5.2 Implémentation** : `ExampleRetriever`, prompt v4, piège des guillemets doubles (bon exemple de validation des données).
- **Ch6 Évaluation** : ligne « + exemples dynamiques » du tableau d'ablations.

Captures d'écran à faire : `ch5_build_example_bank.png` (sortie du script avec les trois recherches de contrôle), `ch5_streamlit_exemples.png` (panneau « Exemples similaires »), `ch6_bird_exemples.png`.
