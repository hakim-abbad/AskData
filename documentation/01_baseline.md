# 01 — Baseline Text-to-SQL de bout en bout (phase 1)

> Auteurs : Hakim Abbad El Andaloussi, Achraf El Khadrissi · Date : 2026-11-24 · Chapitres du rapport : Ch5.2, Ch5.3, Ch5.4, Ch6

---

## 1. Objectif de la partie

La phase 1 construit la **version la plus simple possible** d'AskData qui fonctionne de bout en bout : on pose une question, un LLM écrit une requête SQL, on la vérifie, on l'exécute en lecture seule et on affiche le résultat. On **mesure** ensuite cette version sur le benchmark BIRD mini-dev.

Pourquoi commencer simple ? Parce que le rapport doit prouver que chaque amélioration de la phase 2 (sélection du schéma par RAG, exemples dynamiques, auto-correction, clarification, détection de langue) **apporte réellement quelque chose**. Pour le prouver, il faut un point de référence mesuré dans les mêmes conditions : c'est la **baseline**, première ligne du tableau d'ablations du chapitre 6.

Ce que la baseline fait, et ce qu'elle ne fait **pas** (volontairement) :

```mermaid
flowchart LR
    Q[Question] --> P[Prompt = question + schéma COMPLET<br/>+ evidence BIRD si évaluation]
    P --> G[LLM qwen2.5-coder:7b<br/>via litellm / Ollama]
    G --> X[Extraction du SQL<br/>dans la réponse]
    X --> V[Validation sqlglot<br/>1 instruction, SELECT/WITH, LIMIT]
    V --> E[Exécution askdata_reader<br/>lecture seule, timeout 30 s]
    E --> R[Résultat structuré<br/>AgentResult pydantic]

    subgraph Absent[Phase 2 — absent de la baseline]
      L[Détection de langue / clarification]
      S[Sélection du schéma RAG]
      F[Exemples dynamiques few-shot]
      C[Auto-correction 3 essais]
    end
    style Absent stroke-dasharray: 5 5
```

Place dans le pipeline global : la baseline réalise les étapes « génération SQL », « validation sqlglot », « exécution en lecture seule » et une version minimale de « réponse » (tableau + SQL affiché, sans graphique ni explication). Les autres étapes du pipeline viendront s'insérer autour de ce squelette sans le remplacer.

---

## 2. Ce qui a été réalisé

- **LLM local** : modèle `qwen2.5-coder:7b` (Q4_K_M, 4,7 Go) installé dans Ollama ; appelé via **litellm**, donc le fournisseur se change par une ligne de `.env` (`LLM_MODEL`).
- **Couche base de données** (`src/askdata/db/`) :
  - connexion **toujours** avec `askdata_reader`, session en lecture seule, `statement_timeout` de 30 s ;
  - **extraction automatique du schéma** depuis le catalogue PostgreSQL : tables, colonnes, types (domaines résolus), clés primaires (y compris composites), clés étrangères ;
  - **rendu texte compact** du schéma pour le prompt ;
  - **exécution** avec limite de lignes configurable, erreurs PostgreSQL rendues lisibles.
- **Validateur SQL** (`src/askdata/tools/sql_validator.py`, sqlglot, dialecte postgres) : une seule instruction, SELECT / WITH / UNION uniquement, refus de toute écriture même cachée (CTE `DELETE … RETURNING`, `SELECT … INTO`, `FOR UPDATE`), refus de fonctions dangereuses (`pg_sleep`, `pg_read_file`…), ajout d'un `LIMIT` si absent, messages d'erreur explicites en français.
- **Agent baseline** (`src/askdata/agent/`) : question + schéma complet → LLM → extraction du SQL → validation → exécution → `AgentResult` (pydantic : question, sql, statut, colonnes, lignes, erreur, latences, tokens…). Prompt dans un **fichier séparé et versionné** (`prompts/baseline_v1.md`).
- **CLI** : `uv run python -m askdata.agent "question"` sur adventureworks (options `--show-prompt`, `--json`, `--max-rows`).
- **BIRD mini-dev en PostgreSQL** : script `scripts/load_bird_minidev_pg.py` qui charge le dump (1 Go) dans une base séparée **`bird_minidev`**, range les 75 tables dans **11 schémas** (un par base BIRD) et donne SELECT à `askdata_reader`.
- **Évaluation** (`eval/run_bird.py`) : execution accuracy globale et par difficulté, taux de SQL valide, latences médiane et p95, prédictions détaillées en JSONL, reprise après interruption (`--resume`), enregistrement de chaque exécution dans **MLflow** (store local SQLite).
- **Interface Streamlit minimale** (`src/askdata/ui/app.py`) : zone de question, SQL généré, tableau de résultats, message d'erreur lisible, schéma consultable, exemples cliquables.
- **Tests pytest** : 46 tests (validateur, extraction de SQL, extraction et rendu du schéma, comparaison des résultats de l'évaluation).
- **Run complet** des 500 questions BIRD mini-dev : score baseline mesuré (section 8).

---

## 3. Fichiers créés ou modifiés

```
AskData/
├── .env.example                     (modifié) + LLM_MODEL, LLM_NUM_CTX, LLM_TEMPERATURE, LLM_MAX_TOKENS,
│                                     LLM_TIMEOUT_S, BIRD_DB, SQL_STATEMENT_TIMEOUT_S, SQL_ROW_LIMIT ;
│                                     MLFLOW_TRACKING_URI passe à sqlite:///mlflow.db
├── .gitignore                       (modifié) ignore mlflow.db, eval/results/*.jsonl et *.log
├── .streamlit/config.toml           Streamlit n'écoute que sur localhost, sans télémétrie
├── scripts/
│   └── load_bird_minidev_pg.py      Charge le dump BIRD mini-dev PostgreSQL dans bird_minidev (11 schémas, droits lecteur)
├── src/askdata/
│   ├── config.py                    Lit .env et expose tous les réglages (base, LLM, limites, MLflow) dans un objet Settings
│   ├── db/
│   │   ├── __init__.py              Réexporte connect, extract_schema, render_schema, execute_query
│   │   ├── connection.py            Ouvre une connexion askdata_reader en lecture seule avec statement_timeout
│   │   ├── schema.py                Lit tables/colonnes/types/PK/FK dans pg_catalog et les rend en texte compact
│   │   └── executor.py              Exécute une requête, limite le nombre de lignes, renvoie un ExecutionResult
│   ├── tools/
│   │   └── sql_validator.py         Vérifie le SQL avec sqlglot (une lecture seule) et ajoute un LIMIT
│   ├── agent/
│   │   ├── __init__.py              Docstring du paquet agent
│   │   ├── __main__.py              CLI « python -m askdata.agent "question" »
│   │   ├── baseline.py              Classe BaselineAgent : prompt → LLM → extraction → validation → exécution
│   │   ├── llm.py                   Appel du LLM via litellm (Ollama local ou API), mesure de latence et de tokens
│   │   ├── models.py                Modèle pydantic AgentResult (résultat structuré de l'agent)
│   │   ├── sql_extract.py           Retrouve le SQL dans la réponse texte du LLM (bloc ```sql, bloc nu, SQL brut)
│   │   └── prompts/
│   │       ├── __init__.py          Chargeur de prompts versionnés (sections system / user)
│   │       └── baseline_v1.md       Prompt de la baseline (version enregistrée dans MLflow)
│   └── ui/
│       └── app.py                   Interface Streamlit minimale sur adventureworks
├── eval/
│   ├── run_bird.py                  Évaluation BIRD mini-dev : EX par difficulté, latences, JSONL, MLflow
│   └── results/
│       ├── *.jsonl                  Prédictions détaillées (une ligne par question) — non versionnées
│       └── *.summary.json           Métriques de chaque run — versionnées
└── tests/
    ├── test_sql_validator.py        Refus DROP/UPDATE/DELETE/INSERT…, instructions multiples, ajout du LIMIT
    ├── test_schema.py               Rendu du schéma (sans base) et extraction réelle sur adventureworks
    ├── test_sql_extract.py          Extraction du SQL dans différentes formes de réponse du LLM
    └── test_eval_compare.py         Comparaison ensembliste des résultats, percentiles, métriques par difficulté
```

Fichiers **non versionnés** produits : `.env` (ajout des mêmes variables), `mlflow.db` (métadonnées MLflow), `mlruns/` (artefacts MLflow), base `bird_minidev` dans le volume Docker.

---

## 4. Explication détaillée du fonctionnement

### 4.1 Le trajet d'une question

```mermaid
sequenceDiagram
    participant U as Utilisateur (CLI / Streamlit)
    participant A as BaselineAgent
    participant DB as PostgreSQL (askdata_reader)
    participant L as LLM (Ollama via litellm)
    participant V as Validateur sqlglot

    Note over A,DB: À la création de l'agent (une fois)
    A->>DB: connect() lecture seule + timeout 30 s
    A->>DB: extract_schema() via pg_catalog
    A->>A: render_schema() → texte compact

    U->>A: run("Quels sont les 5 produits les plus vendus ?")
    A->>L: messages = prompt baseline_v1 (schéma + question)
    L-->>A: texte (« ```sql SELECT ... ``` »)
    A->>A: extract_sql()
    A->>V: validate_sql(sql, row_limit)
    alt refusé
        V-->>A: ok=False + raison
        A-->>U: AgentResult(status="invalid_sql", error=...)
    else accepté
        V-->>A: SQL (+ LIMIT si absent)
        A->>DB: execute_query(sql, row_limit)
        DB-->>A: colonnes + lignes (ou erreur)
        A-->>U: AgentResult(status="ok" | "execution_error", ...)
    end
```

L'agent ne lève **jamais** d'exception vers l'appelant : tout échec est décrit dans le champ `status` (`ok`, `llm_error`, `no_sql`, `invalid_sql`, `execution_error`). C'est ce qui permet à l'évaluation de compter chaque type d'échec, et c'est ce dont la future auto-correction aura besoin (elle relancera le LLM avec le message d'erreur).

### 4.2 Configuration (`src/askdata/config.py`)

Rôle : un seul endroit où sont lus tous les réglages. Entrée : le fichier `.env`. Sortie : un objet `Settings` (pydantic), mis en cache.

```python
@lru_cache
def get_settings() -> Settings:
    load_dotenv(ROOT / ".env", encoding="utf-8-sig")   # utf-8-sig : tolère un BOM Windows
    e = os.environ.get
    s = Settings()                                      # valeurs par défaut
    return Settings(
        pg_reader_user=e("ASKDATA_READER_USER", s.pg_reader_user),   # jamais askdata_admin
        llm_model=e("LLM_MODEL", s.llm_model),          # « ollama_chat/qwen2.5-coder:7b »
        llm_num_ctx=int(e("LLM_NUM_CTX", s.llm_num_ctx)),
        row_limit=int(e("SQL_ROW_LIMIT", s.row_limit)),
        ...
    )
```

Variables ajoutées dans `.env` / `.env.example` :

| Variable | Valeur | Rôle |
|---|---|---|
| `LLM_MODEL` | `ollama_chat/qwen2.5-coder:7b` | modèle au format litellm « fournisseur/modèle » |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | serveur Ollama (existait déjà) |
| `LLM_TEMPERATURE` | `0` | réponses déterministes → évaluations reproductibles |
| `LLM_NUM_CTX` | `16384` | fenêtre de contexte Ollama (le schéma AdventureWorks fait ~4 300 tokens) |
| `LLM_MAX_TOKENS` | `1024` | longueur maximale de la réponse |
| `LLM_TIMEOUT_S` | `600` | délai maximal d'un appel LLM |
| `BIRD_DB` | `bird_minidev` | base PostgreSQL de BIRD mini-dev |
| `SQL_STATEMENT_TIMEOUT_S` | `30` | durée maximale d'une requête SQL |
| `SQL_ROW_LIMIT` | `1000` | LIMIT ajouté et lignes lues au maximum (CLI / interface) |
| `MLFLOW_TRACKING_URI` | `sqlite:///mlflow.db` | store MLflow local (voir section 9) |

### 4.3 Connexion (`src/askdata/db/connection.py`)

Rôle : ouvrir une connexion **avec le seul rôle lecteur**. Entrées : nom de la base (défaut `adventureworks`), `search_path` optionnel. Sortie : une connexion psycopg.

```python
options = (f"-c statement_timeout={s.statement_timeout_s * 1000} "   # en millisecondes
           "-c default_transaction_read_only=on")                    # toute écriture refusée
if search_path:
    options += f" -c search_path={search_path}"   # BIRD : tables non qualifiées → schéma de la base
host = "127.0.0.1" if s.pg_host == "localhost" else s.pg_host        # voir section 9
conn = psycopg.connect(host=host, user=s.pg_reader_user, password=s.pg_reader_password,
                       dbname=dbname or s.pg_db, options=options, autocommit=True)
```

Trois protections se cumulent : (1) le rôle `askdata_reader` n'a que SELECT ; (2) la session est en lecture seule ; (3) le `statement_timeout` coupe toute requête trop longue. Le validateur SQL (4.6) est une quatrième barrière, en amont.

### 4.4 Extraction du schéma (`src/askdata/db/schema.py`)

Rôle : décrire automatiquement la base au LLM. Entrées : une connexion, une liste optionnelle de schémas. Sortie : `DatabaseSchema` (liste de `Table` avec `columns`, `primary_key`, `foreign_keys`).

Deux requêtes sur le **catalogue système** `pg_catalog` :

1. **Colonnes** : `pg_class` (tables, `relkind IN ('r','p')`, donc les vues sont exclues) × `pg_attribute` (colonnes) × `pg_type`. Si le type est un **domaine** (AdventureWorks définit `"Name"` = `varchar(50)` et `"Flag"` = `boolean`), on affiche son type de base, plus parlant pour le LLM. Seules les tables lisibles par le rôle connecté sont retenues (`has_table_privilege`).
2. **Contraintes** : `pg_constraint` (type `p` = clé primaire, `f` = clé étrangère). Les colonnes sont remises dans l'ordre de la contrainte grâce à `unnest(conkey) WITH ORDINALITY`, ce qui gère les clés **composites**.

```sql
-- extrait : un domaine est remplacé par son type de base
CASE WHEN t.typtype = 'd' THEN format_type(t.typbasetype, t.typtypmod)
     ELSE format_type(a.atttypid, a.atttypmod) END
```

Le rendu `render_schema()` produit un bloc par table, sur le principe « une ligne de colonnes + une ligne par clé étrangère » :

```
sales.salesorderdetail (salesorderid integer, salesorderdetailid integer, carriertrackingnumber varchar(25), orderqty smallint, productid integer, specialofferid integer, unitprice numeric, ...)
  PK: (salesorderid, salesorderdetailid)
  FK: salesorderid -> sales.salesorderheader(salesorderid)
  FK: specialofferid, productid -> sales.specialofferproduct(specialofferid, productid)
```

- `PK` en fin de colonne si la clé primaire est simple, ligne `PK: (...)` si elle est composite ;
- les types verbeux sont raccourcis (`character varying(50)` → `varchar(50)`, `timestamp without time zone` → `timestamp`) pour économiser des tokens ;
- les identifiants sont mis entre guillemets **seulement** quand PostgreSQL l'exige (`"Free Meal Count (K-12)"` dans BIRD), pour que le LLM recopie la bonne syntaxe ;
- `qualify=True` préfixe par le schéma (`sales.customer`) : indispensable pour AdventureWorks (5 schémas) ; `qualify=False` pour BIRD (un schéma par base, désigné par `search_path`).

Tailles mesurées du schéma rendu : AdventureWorks **68 tables, 456 colonnes, 90 clés étrangères, 18 127 caractères (4 319 tokens de prompt au total)** ; bases BIRD de 414 caractères (`debit_card_specializing`, `toxicology`) à 5 182 caractères (`european_football_2`).

### 4.5 Exécution (`src/askdata/db/executor.py`)

Rôle : exécuter une requête validée. Entrées : connexion, SQL, `row_limit`. Sortie : `ExecutionResult(ok, columns, rows, truncated, error, latency_s)`.

```python
cur.execute(sql)
rows = cur.fetchmany(row_limit + 1)        # +1 : savoir si c'est tronqué sans tout rapatrier
...
except psycopg.errors.QueryCanceled:       # statement_timeout atteint
    return ExecutionResult(ok=False, error="Délai dépassé (statement_timeout) : requête annulée.")
except psycopg.Error as exc:               # erreur SQL : message principal + indice PostgreSQL
    msg = exc.diag.message_primary + (f" (indice : {exc.diag.message_hint})" if ... else "")
```

Les messages d'erreur de PostgreSQL sont conservés tels quels (par exemple `column t2.consumption does not exist (indice : Perhaps you meant to reference the column "t1.consumption")`) : ils sont lisibles par un humain **et** exploitables par la future boucle d'auto-correction.

### 4.6 Validateur SQL (`src/askdata/tools/sql_validator.py`)

Rôle : refuser tout ce qui n'est pas une lecture **avant** d'envoyer quoi que ce soit à la base. Entrées : texte SQL, `row_limit`. Sortie : `ValidationResult(ok, sql, error, limit_added)`.

```mermaid
flowchart TD
    A[SQL brut] --> B{sqlglot.parse<br/>dialecte postgres}
    B -->|erreur| X1[refus : syntaxe]
    B --> C{nombre d'instructions}
    C -->|0| X2[refus : vide]
    C -->|>1| X3[refus : une seule instruction]
    C -->|1| D{parcours de l'arbre :<br/>INSERT, UPDATE, DELETE, MERGE, CREATE, DROP,<br/>ALTER, TRUNCATE, GRANT, SET, COMMIT,<br/>SELECT INTO, FOR UPDATE, commande inconnue ?}
    D -->|oui| X4[refus : instruction interdite]
    D --> E{fonction interdite ?<br/>pg_sleep, pg_read_file, dblink...}
    E -->|oui| X5[refus : fonction interdite]
    E --> F{racine = SELECT / UNION /<br/>INTERSECT / EXCEPT ?}
    F -->|non| X6[refus : pas une requête de lecture]
    F --> G{LIMIT ou FETCH présent ?}
    G -->|non| H[ajout LIMIT row_limit<br/>SQL régénéré par sqlglot]
    G -->|oui| I[SQL d'origine conservé]
```

Points importants :

- l'arbre est parcouru **en entier** (`tree.walk()`) : `WITH d AS (DELETE FROM t RETURNING *) SELECT * FROM d` commence par `WITH`/`SELECT` mais contient un `DELETE` ; il est refusé ;
- `SELECT * INTO copie FROM t` est une lecture en apparence mais **crée une table** : refusé ;
- quand aucun LIMIT n'est ajouté, on renvoie le **texte d'origine** (sans le `;` final) plutôt que le SQL régénéré par sqlglot, pour ne rien altérer ;
- `EXPLAIN`, `COPY`, `VACUUM`, que sqlglot ne sait pas analyser finement, deviennent des nœuds `Command` : refusés.

```python
for node in tree.walk():
    for node_type, label in _FORBIDDEN_NODES.items():
        if isinstance(node, node_type):
            return _ko(f"Instruction interdite : {label}. Seules les lectures (SELECT / WITH) sont autorisées.")
...
if row_limit is not None and tree.args.get("limit") is None and tree.args.get("fetch") is None:
    tree = tree.limit(row_limit, copy=True)          # fonctionne aussi sur UNION / WITH
    return ValidationResult(ok=True, sql=tree.sql(dialect="postgres"), limit_added=True)
```

### 4.7 Appel du LLM (`src/askdata/agent/llm.py`)

Rôle : envoyer une conversation à n'importe quel LLM. Entrée : liste de messages `{"role", "content"}`. Sortie : `LLMResponse(text, model, latency_s, prompt_tokens, completion_tokens)`.

```python
kwargs = {"temperature": s.llm_temperature, "max_tokens": s.llm_max_tokens, "timeout": s.llm_timeout_s}
if model.startswith(("ollama/", "ollama_chat/")):
    kwargs["api_base"] = s.ollama_base_url
    kwargs["num_ctx"] = s.llm_num_ctx     # sinon Ollama tronque silencieusement le prompt
    kwargs["seed"] = 42
elif s.llm_api_key:
    kwargs["api_key"] = s.llm_api_key     # fournisseur API (comparaison prévue au chapitre 6)
resp = litellm.completion(model=model, messages=messages, **kwargs)
```

`LITELLM_LOCAL_MODEL_COST_MAP=True` est fixé avant l'import pour que litellm ne télécharge pas sa table de prix au démarrage (fonctionnement hors ligne).

### 4.8 Prompt versionné (`src/askdata/agent/prompts/baseline_v1.md`)

Le prompt est un fichier texte en deux sections, `=== system ===` et `=== user ===`. Son nom de fichier **est** sa version (`baseline_v1`) : elle est enregistrée dans chaque `AgentResult` et dans MLflow. Toute modification future se fera dans un nouveau fichier (`baseline_v2.md`…), pour que les anciens scores restent comparables.

Le prompt est rédigé en anglais (langue où les modèles de code sont les plus solides) et précise que la question peut être en français, anglais ou darija. Il demande : une seule requête en lecture, uniquement les tables/colonnes du schéma, les guillemets recopiés, la syntaxe PostgreSQL, uniquement les colonnes utiles, et la réponse dans un bloc ```sql. Le message utilisateur contient le schéma, l'indice `evidence` (s'il y en a un, sous la forme `Hint (domain knowledge): ...`) et la question.

### 4.9 Extraction du SQL (`src/askdata/agent/sql_extract.py`)

Les modèles ne respectent pas toujours le format demandé. `extract_sql()` essaie dans l'ordre : bloc ```sql, bloc ``` sans langage, bloc ouvert mais non fermé, puis SQL « nu » à partir du premier `SELECT`/`WITH`. Si le modèle ajoute une phrase après un `;`, elle est coupée.

### 4.10 L'agent (`src/askdata/agent/baseline.py`)

```python
class BaselineAgent:
    def __init__(self, dbname=None, schemas=None, search_path=None, qualify=True, ..., conn=None):
        self.conn = conn or connect(dbname, search_path=search_path)
        self.schema = extract_schema(self.conn, schemas)          # une seule fois
        self.schema_text = render_schema(self.schema, qualify=qualify)

    def run(self, question, evidence=None) -> AgentResult:
        resp = llm.complete(self.build_messages(question, evidence))   # 1. génération
        sql = extract_sql(resp.text)                                    # 2. extraction
        check = validate_sql(sql, self.row_limit)                       # 3. validation
        res = execute_query(self.conn, check.sql, self.row_limit)       # 4. exécution
        return AgentResult(status="ok" if res.ok else "execution_error", ...)
```

Le schéma est extrait **une seule fois** à la création : pour l'évaluation BIRD, un agent est créé par base (11 au total), puis réutilisé pour toutes ses questions.

`AgentResult` (`models.py`) contient : `question`, `sql` (le SQL réellement exécuté), `status`, `columns`, `rows`, `row_count`, `truncated`, `error`, `latency_s` (total), `llm_latency_s`, `db_latency_s`, `raw_llm_output`, `model`, `prompt_version`, `prompt_tokens`, `completion_tokens`.

### 4.11 BIRD mini-dev dans PostgreSQL (`scripts/load_bird_minidev_pg.py`)

**Organisation d'origine du dump** (inspectée avant chargement) :

- `MINIDEV_postgresql/BIRD_dev.sql` : un seul fichier `pg_dump` en SQL texte (1 001,9 Mo, PostgreSQL 14.12) ;
- les **75 tables des 11 bases** sont toutes dans le **même schéma `public`**, sans préfixe de base ; aucune collision de nom entre bases (vérifié avec `MINIDEV/dev_tables.json`, qui donne la liste des tables de chaque `db_id`) ;
- noms de tables et de colonnes en minuscules, sauf les colonnes avec espaces ou parenthèses, entre guillemets (`"Free Meal Count (K-12)"`) ;
- données en blocs `COPY` (75), puis 68 clés primaires et 87 clés étrangères, quelques séquences ;
- 99 lignes `ALTER TABLE … OWNER TO xiaolongli` (rôle de l'auteur du dump, inexistant chez nous).
- `MINIDEV/mini_dev_postgresql.json` : 500 questions, chacune avec `question_id`, `db_id`, `question`, `evidence`, `SQL` (référence, en dialecte PostgreSQL) et `difficulty` (148 simple, 250 moderate, 102 challenging).

| db_id | tables | questions |
|---|---|---|
| formula_1 | 13 | 66 |
| superhero | 10 | 52 |
| card_games | 6 | 52 |
| european_football_2 | 7 | 51 |
| thrombosis_prediction | 3 | 50 |
| codebase_community | 8 | 49 |
| student_club | 8 | 48 |
| toxicology | 4 | 40 |
| financial | 8 | 32 |
| debit_card_specializing | 5 | 30 |
| california_schools | 3 | 30 |

**Ce que fait le script** :

```mermaid
flowchart LR
    A[CREATE DATABASE bird_minidev<br/>OWNER askdata_admin] --> B[BIRD_dev.sql lu ligne à ligne<br/>lignes OWNER TO xiaolongli retirées]
    B -->|stdin| C[psql askdata_admin<br/>--single-transaction, ON_ERROR_STOP]
    C --> D[CREATE SCHEMA financial, formula_1, ...<br/>ALTER TABLE public.t SET SCHEMA db_id]
    D --> E[GRANT CONNECT / USAGE / SELECT<br/>à askdata_reader]
    E --> F[ANALYZE + résumé + test DELETE refusé]
```

- le dump est **diffusé** vers `psql` (jamais chargé en mémoire en entier), dans **une seule transaction** : en cas d'erreur, rien n'est à moitié chargé ;
- `ALTER TABLE … SET SCHEMA` déplace aussi les index, contraintes et séquences de la table ; les clés étrangères restent valides ;
- pour une question de la base `financial`, l'agent se connecte avec `search_path=financial` : le SQL de référence (qui écrit `FROM account`, sans préfixe) s'exécute **sans modification**, et le LLM ne peut pas atteindre par erreur les tables d'une autre base ;
- le script est **idempotent** : relancé, il ne recharge pas (sauf `--force`) mais réapplique les droits.

### 4.12 Évaluation (`eval/run_bird.py`)

```mermaid
flowchart TD
    Q[mini_dev_postgresql.json<br/>500 questions] --> L{pour chaque question}
    L --> A[agent de sa base db_id<br/>schéma de CETTE base uniquement]
    A --> P[SQL prédit<br/>question + evidence → LLM → validation → exécution]
    L --> G[SQL de référence exécuté<br/>même connexion, même limite]
    P --> C{ensemble des lignes<br/>prédit = référence ?}
    G --> C
    C --> J[ligne JSONL écrite immédiatement]
    J --> L
    J --> M[métriques : EX globale et par difficulté,<br/>SQL valide, latences médiane / p95]
    M --> F[MLflow : paramètres + métriques<br/>+ artefacts JSONL, résumé, prompt]
```

**Choix notés (demandés par le cahier des charges)** :

- **Schéma limité à la base de la question** (`db_id`) : le LLM ne voit que les tables de cette base, en entier (pas de sélection fine : ce sera le RAG de la phase 2).
- **Le champ `evidence` est fourni au LLM.** C'est le protocole standard de BIRD (« with oracle knowledge ») : les scores publiés sur le classement BIRD sont presque tous mesurés avec evidence. Exemple d'evidence : *« ratio of customers who pay in EUR against customers who pay in CZK = count(Currency = 'EUR') / count(Currency = 'CZK') »*. Sans evidence, la tâche est beaucoup plus dure et les scores ne sont pas comparables à la littérature. L'option `--no-evidence` permet de mesurer cet écart plus tard (ablation).
- **Comparaison par ensembles de lignes** : comme le script officiel de BIRD, `set(lignes prédites) == set(lignes de référence)` ; l'ordre des lignes et les doublons sont ignorés, l'ordre des **colonnes** compte.
- **Normalisation des nombres** : `Decimal` et `float` sont arrondis à 4 décimales avant comparaison. PostgreSQL renvoie `numeric` pour une division de `numeric` et `float8` pour `REAL` ; deux requêtes équivalentes donneraient sinon `0.3333` et `Decimal('0.33333333')`. C'est légèrement plus tolérant que le script officiel (SQLite, comparaison stricte).
- **Limite de lignes de 100 000** en évaluation (au lieu de 1 000 en CLI) : 13 requêtes de référence renvoient plus de 1 000 lignes (jusqu'à 29 936) ; un LIMIT 1 000 ajouté à la prédiction aurait faussé la comparaison. Le même plafond s'applique à la prédiction et à la référence.
- **Taux de SQL valide** = requête acceptée par le validateur **et** exécutée sans erreur par PostgreSQL. On publie aussi le taux d'acceptation par le validateur seul.
- **Latence** = temps total par question côté agent (LLM + validation + exécution du SQL prédit), hors exécution de la référence.

Fonctions principales :

```python
def _norm_value(v):                       # rend comparables numeric / float
    if isinstance(v, (float, Decimal)):
        return round(float(v), FLOAT_DECIMALS)
    return v

def results_match(pred_rows, gold_rows) -> bool:
    return rows_as_set(pred_rows) == rows_as_set(gold_rows)

def compute_metrics(records) -> dict:     # EX, ex_simple/moderate/challenging, valid_sql_rate,
    ...                                   # latency_median_s, latency_p95_s, n_execution_error...
```

Chaque ligne du JSONL contient : `question_id`, `db_id`, `difficulty`, `question`, `evidence`, `gold_sql`, `pred_sql`, `status`, `error`, `correct`, `gold_error`, nombres de lignes, aperçu des 5 premières lignes de chaque côté, latences, tokens et la réponse brute du LLM : de quoi faire l'**analyse d'erreurs** du chapitre 6 sans relancer le modèle.

Dans **MLflow** (expérience `askdata-bird-minidev`) : paramètres (`model`, `prompt_version`, `use_evidence`, `num_ctx`, `temperature`, `max_tokens`, `row_limit`, `statement_timeout_s`, `float_decimals`, `limit`…), tags (`phase=1-baseline`, `git_commit`, date), métriques (toutes celles de `compute_metrics` + `wall_time_s`) et artefacts (JSONL, résumé JSON, fichier du prompt).

### 4.13 Interface Streamlit (`src/askdata/ui/app.py`)

- l'agent est créé une seule fois par processus (`@st.cache_resource`) : connexion et schéma ne sont pas relus à chaque question ;
- barre latérale : taille du schéma, schéma complet envoyé au LLM (dépliable), 3 exemples cliquables ;
- formulaire : zone de question, bouton « Demander » ;
- résultat : SQL généré (coloré), tableau `st.dataframe`, ou message d'erreur **lisible** selon le statut (LLM arrêté, pas de SQL, SQL refusé, erreur PostgreSQL) avec le détail technique en dessous ; latences et version du prompt ; réponse brute du LLM dépliable ;
- `.streamlit/config.toml` limite l'écoute à `localhost` : par défaut, Streamlit s'exposait sur le réseau local (« Network URL ») alors que l'interface interroge la base.

---

## 5. Concepts techniques expliqués

**Text-to-SQL.** Traduire une question en langage naturel en requête SQL. La difficulté n'est pas la syntaxe SQL mais la compréhension : quelles tables, quelles colonnes, quelles jointures, quel filtre correspond à « les plus vendus » ?

**Baseline et ablation.** Une *baseline* est la version de référence, volontairement simple, contre laquelle on mesure les améliorations. Une *ablation* consiste à retirer (ou ajouter) un seul composant et à mesurer l'effet sur le score : c'est la seule façon de dire qu'un composant « sert à quelque chose ».

**LLM et modèle de code.** Un LLM (*Large Language Model*) prédit le texte suivant, token par token. Un modèle « coder » (ici Qwen2.5-Coder, 7 milliards de paramètres) a été entraîné en grande partie sur du code, SQL compris : il écrit du SQL plus correct qu'un modèle généraliste de même taille.

**Quantification (Q4_K_M).** Les poids du modèle sont stockés sur environ 4 bits au lieu de 16 : le modèle 7B passe de ~15 Go à 4,7 Go, au prix d'une petite perte de qualité. Indispensable pour tourner sur un PC portable.

**Token et fenêtre de contexte (`num_ctx`).** Un token est un morceau de mot (~4 caractères en anglais). La fenêtre de contexte est le nombre maximal de tokens que le modèle lit d'un coup (prompt + réponse). Si le prompt dépasse, Ollama **coupe le début sans prévenir** : le modèle ne verrait qu'une partie du schéma. D'où `LLM_NUM_CTX=16384`.

**Déchargement GPU / CPU.** La carte graphique (4 Go de VRAM ici) calcule beaucoup plus vite que le processeur. Le modèle (4,7 Go) plus sa mémoire de contexte ne tiennent pas entièrement en VRAM : Ollama place environ 41 % des couches sur le GPU et 59 % sur le CPU, ce qui ralentit la génération (~3 tokens/s mesurés).

**Température.** Règle le hasard dans le choix des tokens. À 0, le modèle prend toujours le token le plus probable : même question → même SQL, donc évaluation reproductible.

**litellm.** Bibliothèque qui offre une seule fonction `completion()` pour plus de 100 fournisseurs de LLM (Ollama, OpenAI, Anthropic, Google…). Changer de fournisseur = changer la chaîne `LLM_MODEL`.

**Schéma de base de données et catalogue.** Le schéma décrit la structure : tables, colonnes, types, clés. PostgreSQL le stocke lui-même dans des tables système (`pg_catalog`) qu'on peut interroger en SQL : c'est ce que fait `extract_schema()`.

**Clé primaire / clé étrangère.** La clé primaire identifie une ligne de façon unique (`productid`). Une clé étrangère indique qu'une colonne pointe vers la clé d'une autre table (`salesorderdetail.productid → product.productid`) : c'est l'information dont le LLM a besoin pour écrire les bonnes jointures. Une clé *composite* est formée de plusieurs colonnes.

**Domaine PostgreSQL.** Un type défini par l'utilisateur à partir d'un type de base, avec éventuellement des contraintes. AdventureWorks définit `"Name"` (= `varchar(50)`) : on l'affiche comme `varchar(50)`, que le LLM connaît.

**Schéma PostgreSQL et `search_path`.** Un *schéma* PostgreSQL est un espace de noms à l'intérieur d'une base (comme un dossier). `search_path` dit dans quel(s) schéma(s) chercher une table écrite sans préfixe. Avec `search_path=financial`, `FROM account` signifie `financial.account`.

**Analyse syntaxique et AST (sqlglot).** sqlglot transforme le texte SQL en arbre (*Abstract Syntax Tree*) : chaque nœud est une construction (`Select`, `Join`, `Delete`…). Vérifier la sécurité sur l'arbre est bien plus fiable que chercher des mots-clés dans le texte (un mot `delete` peut être dans une chaîne ; un `DELETE` peut être caché dans un `WITH`).

**Transaction en lecture seule et `statement_timeout`.** Une transaction `READ ONLY` refuse toute écriture, quel que soit le droit du rôle. `statement_timeout` annule toute requête qui dépasse la durée fixée (protection contre une jointure explosive écrite par le LLM).

**BIRD et BIRD mini-dev.** BIRD (*BIg Bench for laRge-scale Database Grounded Text-to-SQL Evaluation*) est un benchmark de Text-to-SQL sur de vraies bases « sales » et volumineuses. Mini-dev en est un sous-ensemble de 500 questions, publié en SQLite, MySQL et PostgreSQL. Chaque question a un niveau de difficulté et un indice métier, **evidence**, qui donne par exemple la formule d'un ratio ou le codage d'une valeur.

**Execution accuracy (EX).** Proportion de questions pour lesquelles le SQL prédit renvoie **le même résultat** que le SQL de référence. On compare les résultats, pas le texte SQL : deux requêtes écrites différemment mais équivalentes comptent comme justes.

**Médiane et 95e centile (p95).** La médiane est la latence en dessous de laquelle se trouvent la moitié des questions ; le p95, celle en dessous de laquelle se trouvent 95 % des questions. Le p95 montre les cas lents que la moyenne cache.

**MLflow.** Outil de suivi d'expériences : chaque exécution (*run*) enregistre ses paramètres (modèle, prompt…), ses métriques (EX…) et ses fichiers (*artefacts*). On compare ensuite les runs dans une interface web (`mlflow ui`).

**Streamlit.** Bibliothèque Python qui transforme un script en application web : chaque interaction relance le script de haut en bas ; `st.cache_resource` garde les objets coûteux (ici l'agent) entre deux relances.

---

## 6. Choix techniques et alternatives écartées

| Choix | Pourquoi | Alternatives écartées |
|---|---|---|
| `qwen2.5-coder:7b` (Q4_K_M) | Meilleur modèle de code ouvert ~7B pour le SQL au moment du choix ; même taille que la cible du fine-tuning LoRA | `qwen2.5-coder:3b` : tient en VRAM et ~3× plus rapide, mais moins précis et éloigné de la cible 7B. Modèles généralistes déjà installés (`llama3.2:3b`, `qwen2.5:3b`) : pas spécialisés code |
| litellm | Une seule interface pour Ollama et les API → comparaison local/API par simple configuration | `langchain-ollama` ou client `ollama` : liés à un fournisseur ; appels HTTP directs : chaque API a son format |
| Température 0 + seed fixe | Reproductibilité des évaluations | Échantillonnage (plusieurs réponses + vote) : coûteux, relève des améliorations |
| Catalogue `pg_catalog` | Types formatés, domaines, clés composites dans l'ordre, filtre par droit de lecture | `information_schema` : plus lent, plus verbeux, clés composites pénibles à reconstruire ; SQLAlchemy `inspect()` : une requête par table, moins de contrôle |
| Rendu compact « table (col type, …) + FK » | 38,6 % de caractères en moins que les `CREATE TABLE` équivalents sur AdventureWorks (18 127 contre 29 529 caractères, mesuré), tout en restant lisible | `CREATE TABLE` complet (format le plus courant dans la littérature) : plus long ; JSON : beaucoup plus de tokens |
| Validateur sur l'AST (sqlglot) + 3 barrières côté base | Défense en profondeur : aucune barrière ne suffit seule | Liste noire de mots-clés par regex : contournable et sujette aux faux positifs |
| Ajout automatique d'un LIMIT | Protège l'interface et la mémoire contre un `SELECT *` sur 1 million de lignes | Refuser les requêtes sans LIMIT : le LLM en oublie souvent, trop d'échecs |
| Prompt dans un fichier versionné | Traçabilité dans MLflow, comparaison des versions de prompt | Prompt en dur dans le code : modifications invisibles dans les résultats |
| Base `bird_minidev` séparée, un schéma par `db_id` | Isolation des 11 bases, SQL de référence exécuté tel quel, `adventureworks` intact | Tout dans `public` : le LLM pourrait viser la table d'une autre base ; 11 bases PostgreSQL : 11 chargements et 11 pools de connexions ; version SQLite de BIRD : ne teste pas notre dialecte cible (PostgreSQL) |
| Evidence fournie au LLM | Protocole standard de BIRD, scores comparables à la littérature | Sans evidence : gardé en option (`--no-evidence`) pour une ablation |
| Comparaison ensembliste + arrondi à 4 décimales | Fidèle au script officiel, robuste aux écarts de type numeric/float propres à PostgreSQL | Comparaison stricte : pénalise des requêtes correctes ; exact match du texte SQL : pénalise des requêtes équivalentes |
| MLflow avec store SQLite local | MLflow 3.18 refuse désormais le store « fichiers » (voir section 9) ; SQLite reste local, sans serveur | Serveur MLflow + PostgreSQL : inutile pour l'instant ; `MLFLOW_ALLOW_FILE_STORE=true` : backend en maintenance, sans avenir |
| JSONL écrit au fil de l'eau + `--resume` | Un run long (92 min pour les 500 questions) peut être interrompu sans rien perdre | Écrire à la fin : tout perdu en cas de coupure |

---

## 7. Comment lancer et tester

Prérequis : phase 0 en place (`uv sync`, `.env` rempli), Docker Desktop lancé, Ollama installé.

```bash
# 0. Services
docker compose up -d                       # askdata-postgres doit être « healthy »
ollama pull qwen2.5-coder:7b               # 4,7 Go, une seule fois

# 1. Charger BIRD mini-dev dans PostgreSQL (une seule fois, ~4 min)
uv run python scripts/load_bird_minidev_pg.py
# attendu en fin :
#   TOTAL  75 tables  3,898,114 lignes
#   [ok] DELETE refusé pour askdata_reader : ERROR:  cannot execute DELETE in a read-only transaction

# 2. Une question en ligne de commande (adventureworks)
uv run python -m askdata.agent "Quels sont les 5 produits les plus vendus ?"
uv run python -m askdata.agent "Quels sont les 5 produits les plus vendus ?" --show-prompt   # voir le prompt
uv run python -m askdata.agent "..." --json                                                  # AgentResult brut

# 3. Interface web
uv run streamlit run src/askdata/ui/app.py
# puis ouvrir http://localhost:8501 (ou le port affiché si 8501 est déjà pris)

# 4. Tests
uv run pytest

# 5. Évaluation BIRD mini-dev
uv run python eval/run_bird.py --limit 20          # essai rapide (~10 min)
uv run python eval/run_bird.py                     # les 500 questions (92 min mesurées sur cette machine)
uv run python eval/run_bird.py --resume eval/results/<fichier>.jsonl   # reprendre un run interrompu
uv run python eval/run_bird.py --no-evidence       # ablation sans evidence (non encore mesurée)
uv run python eval/run_bird.py --model openai/gpt-4o-mini   # autre modèle (clé dans LLM_API_KEY)

# 6. Consulter les runs dans MLflow
uv run mlflow ui --backend-store-uri sqlite:///mlflow.db    # puis http://127.0.0.1:5000
```

Exemple réel (sortie de la commande 2, exécutée le 2026-11-24) :

```
Question : Quels sont les 5 produits les plus vendus ?
Modèle   : ollama_chat/qwen2.5-coder:7b (prompt baseline_v1)

SQL :
SELECT p.productid, p.name, SUM(sod.orderqty) AS total_quantity_sold
FROM production.product p
JOIN sales.salesorderdetail sod ON p.productid = sod.productid
GROUP BY p.productid, p.name
ORDER BY total_quantity_sold DESC
LIMIT 5

productid | name                       | total_quantity_sold
----------+----------------------------+--------------------
712       | AWC Logo Cap               | 8311
870       | Water Bottle - 30 oz.      | 6815
711       | Sport-100 Helmet, Blue     | 6743
715       | Long-Sleeve Logo Jersey, L | 6592
708       | Sport-100 Helmet, Black    | 6532

5 ligne(s)
Latence : 58.5 s (LLM 57.1 s, base 1255 ms) ; tokens prompt=4319, réponse=64
```

La première question après le démarrage d'Ollama inclut le chargement du modèle en mémoire (`load_duration` de 16,5 s mesuré par un appel direct à l'API Ollama).

---

## 8. Résultats obtenus

Tous les chiffres ci-dessous viennent d'exécutions réelles (2026-11-24 et 2026-11-25), sur la machine de développement (RTX 3050 4 Go, modèle `qwen2.5-coder:7b` Q4_K_M via Ollama, température 0, seed 42).

### 8.1 Score baseline BIRD mini-dev (500 questions) — première ligne du tableau d'ablations

Sortie de `uv run python eval/run_bird.py` (fin du run, 2026-11-25 à 0 h 17) :

```
================ Résultats BIRD mini-dev ================
Questions évaluées        : 500
Execution accuracy (EX)   : 42.8%
  - simple                  : 58.8%  (n=148)
  - moderate                : 38.8%  (n=250)
  - challenging             : 29.4%  (n=102)
SQL valide (exécuté)      : 81.2%
Accepté par le validateur : 99.6%
Échecs : llm=0 no_sql=0 invalid=2 exec=92 | gold en erreur=0
Latence médiane / p95     : 9.1 s / 22.7 s (moyenne 11.0 s)
Tokens de prompt          : moyenne 704, max 1675
Durée totale              : 92.0 min (dont cette exécution 92.0 min)
MLflow      : expérience « askdata-bird-minidev », run d85f979dac3b40448f5ef928d10164c5
```

| Configuration | Modèle | Prompt | Evidence | EX | simple | moderate | challenging | SQL valide | Latence méd. / p95 |
|---|---|---|---|---|---|---|---|---|---|
| **Baseline (phase 1)** | qwen2.5-coder:7b (local) | baseline_v1 | oui | **42,8 %** | 58,8 % | 38,8 % | 29,4 % | 81,2 % | 9,1 s / 22,7 s |

Fichiers : `eval/results/bird_minidev_qwen2.5-coder-7b_baseline_v1_n500_20261124-224533.summary.json` (versionné) et `.jsonl` (les 500 prédictions, non versionné, aussi enregistré comme artefact MLflow).

**Répartition des 500 questions :**

| Issue | Nombre | Part |
|---|---|---|
| SQL exécuté, résultat identique à la référence | 214 | 42,8 % |
| SQL exécuté, résultat différent (erreur de sens) | 192 | 38,4 % |
| Erreur PostgreSQL à l'exécution | 92 | 18,4 % |
| Refusé par le validateur (syntaxe non analysable) | 2 | 0,4 % |
| Erreur du LLM / pas de SQL dans la réponse | 0 | 0 % |

Les 2 refus du validateur sont des erreurs de syntaxe du LLM (q1185 « Expected END after CASE », q1232 « Unexpected token »), pas des tentatives d'écriture : sur les 500 questions, le modèle n'a jamais produit d'instruction de modification.

**Par base (trié par EX) :**

| Base | Questions | EX | Erreurs d'exécution |
|---|---|---|---|
| superhero | 52 | 73,1 % | 2 |
| student_club | 48 | 66,7 % | 9 |
| debit_card_specializing | 30 | 50,0 % | 7 |
| card_games | 52 | 44,2 % | 4 |
| european_football_2 | 51 | 41,2 % | 11 |
| codebase_community | 49 | 38,8 % | 9 |
| formula_1 | 66 | 36,4 % | 13 |
| toxicology | 40 | 35,0 % | 6 |
| california_schools | 30 | 33,3 % | 7 |
| thrombosis_prediction | 50 | 28,0 % | 13 |
| financial | 32 | 12,5 % | 11 |

**Nature des 94 échecs techniques** (92 erreurs PostgreSQL + 2 refus), classés par mots-clés du message d'erreur :

| Cause | Nombre |
|---|---|
| Colonne inexistante (`column … does not exist`) | 47 |
| Fonction inexistante ou mauvais type d'argument (souvent une fonction SQLite/MySQL, ex. `strftime`, ou `ROUND(double, int)`) | 15 |
| `GROUP BY` / agrégat mal formé | 8 |
| Opérateur sur types incompatibles | 6 |
| Division par zéro | 5 |
| Colonne ambiguë | 4 |
| Table inexistante | 2 |
| Syntaxe (PostgreSQL ou validateur) | 3 |
| Autres (alias de table répété, `LIMIT #,#` de MySQL, `ANY` sans tableau, conversion de type) | 4 |

Lecture : la moitié des erreurs d'exécution sont des **noms de colonnes inventés ou mal recopiés**, typiquement les cas que l'**auto-correction** (renvoyer le message d'erreur au LLM) et la **sélection de schéma** devraient corriger. Les 192 réponses exécutées mais fausses (erreurs de sens : mauvaise jointure, mauvais filtre, mauvaise colonne renvoyée) relèvent plutôt des **exemples dynamiques** et des descriptions de colonnes.

Remarque sur le jeu : `mini_dev_postgresql.json` contient 500 entrées mais 498 `question_id` distincts — les questions 137 et 138 (base financial) y figurent deux fois à l'identique. Elles ont été évaluées deux fois, comme dans le jeu officiel ; le score n'est pas recalculé.

### 8.2 Essai de 20 questions (avant le run complet)

`uv run python eval/run_bird.py --limit 20` (20 premières questions, toutes sur debit_card_specializing) : EX 55,0 % (simple 55,6 % n=9, moderate 62,5 % n=8, challenging 33,3 % n=3), SQL valide 85 %, validateur 100 %, 3 erreurs d'exécution (`column "segment" does not exist`, `syntax error at or near "UNION"`, `column t2.consumption does not exist`), latence médiane 20,6 s / p95 75,7 s, durée 9,3 min. Run MLflow `8716dcceeb5a462a8b4aaa6f57f3649c`.

L'estimation faite alors pour les 500 questions (3,5 à 4 h, extrapolée depuis european_football_2, la base au plus gros schéma) était pessimiste : la plupart des schémas BIRD sont plus petits, la latence médiane réelle est de 9,1 s et le run a duré **92 min**.

### 8.3 Vérification des requêtes de référence

Les 500 requêtes `SQL` de `mini_dev_postgresql.json` ont été exécutées sur `bird_minidev` avec `askdata_reader` avant l'évaluation : **0 erreur**, 2 résultats vides, 13 résultats de plus de 1 000 lignes (maximum 29 936 lignes) — d'où `--row-limit 100000` dans l'évaluation pour ne pas tronquer la comparaison. Durée totale 17,6 s (max 0,56 s, p95 0,148 s).

### 8.4 Chargement de BIRD mini-dev

Fin de `uv run python scripts/load_bird_minidev_pg.py` : 75 tables déplacées dans 11 schémas, 0 restante dans `public`, **TOTAL 75 tables, 3 898 114 lignes** (estimation ANALYZE), chargement en 215 s, puis `[ok] DELETE refusé pour askdata_reader`. Barrière des privilèges vérifiée séparément (`permission denied for table account`, `permission denied for schema financial` hors droits accordés).

| Schéma | Tables | Lignes |
|---|---|---|
| california_schools | 3 | 29 941 |
| card_games | 6 | 803 445 |
| codebase_community | 8 | 740 646 |
| debit_card_specializing | 5 | 423 050 |
| european_football_2 | 7 | 222 796 |
| financial | 8 | 1 079 680 |
| formula_1 | 13 | 493 257 |
| student_club | 8 | 42 511 |
| superhero | 10 | 10 614 |
| thrombosis_prediction | 3 | 15 252 |
| toxicology | 4 | 36 922 |

### 8.5 Agent sur AdventureWorks (CLI et Streamlit)

- CLI : voir l'exemple réel de la section 7 (SQL correct, 5 lignes, 58,5 s dont 57,1 s de LLM, 4 319 tokens de prompt, 64 tokens de réponse ; schéma AdventureWorks = 68 tables, 456 colonnes, 90 FK, 18 127 caractères).
- Streamlit, piloté sans navigateur par `streamlit.testing.v1.AppTest` (saisie de la question puis clic sur « Demander ») : même SQL, même tableau de 5 lignes ; sous-titres affichés `['SQL généré', 'Résultat — 5 ligne(s)', 'Schéma', 'Exemples']` ; aucune erreur, aucune exception.

### 8.6 Tests et qualité du code

```
$ uv run pytest -q
46 passed in 10.95s
$ uv run ruff check src eval scripts tests
All checks passed!
```

---

## 9. Problèmes rencontrés et solutions

| Problème | Cause | Solution |
|---|---|---|
| `askdata-postgres` arrêté et port 5432 occupé | Le conteneur `maintidoc-pgvector` d'un autre projet publiait 0.0.0.0:5432 | Réglé par l'utilisateur (port libéré) ; `askdata-postgres` redémarré, `healthy`. Aucune modification de `docker-compose.yml` |
| Chaque connexion Python prenait **11 s** | `localhost` est d'abord résolu en IPv6 (`::1`) ; le port Docker n'est publié qu'en IPv4 (127.0.0.1) : la tentative IPv6 attendait tout le `connect_timeout` (10 s) | `connection.py` remplace `localhost` par `127.0.0.1` : connexion en 0,03 s (5 mesures entre 0,029 et 0,038 s) |
| Types `"Name"`, `"Flag"` dans le schéma rendu | Ce sont des domaines AdventureWorks, `format_type` renvoie le nom du domaine | Jointure sur `pg_type` et affichage du type de base (`varchar(50)`, `bool`) |
| Dump BIRD : lignes `OWNER TO xiaolongli` | Rôle de l'auteur du dump, absent chez nous ; avec `ON_ERROR_STOP` le chargement échouerait | 99 lignes filtrées à la volée pendant la diffusion vers psql |
| Premier appel au modèle : `llama-server process has terminated: exit status 0xc0000409 … CUDA error: shared object initialization failed` | Échec ponctuel de l'initialisation CUDA d'Ollama au premier chargement, juste après le téléchargement | Diagnostic : appels directs à l'API Ollama avec `num_ctx` par défaut, 8 192 et 16 384 → tous OK. Relance de la CLI : OK. Plus reproduit ensuite |
| MLflow : `The filesystem tracking backend (e.g., './mlruns') is in maintenance mode…` | MLflow 3.18 refuse par défaut le store « fichiers » prévu en phase 0 | `MLFLOW_TRACKING_URI=sqlite:///mlflow.db` (store local SQLite, chemin rendu absolu), artefacts dans `mlruns/` ; le run de 20 questions a été enregistré a posteriori via `--resume` (aucune question rejouée) |
| `--resume` avec un chemin relatif : `ValueError … is not in the subpath` | Comparaison d'un chemin relatif avec la racine absolue | Chemin résolu (`.resolve()`) |
| Streamlit : `Port 8501 is not available` | Une autre application écoutait déjà sur 8501 (le health-check « ok » venait d'elle) | Test sur le port 8502 ; documenté dans la section 7 |
| Streamlit exposé sur le réseau (`Network URL`, `External URL`) | Comportement par défaut de Streamlit (0.0.0.0) | `.streamlit/config.toml` : `address = "localhost"` |
| Avertissement Streamlit `use_container_width` déprécié | API Streamlit 1.67 | Remplacé par `width="stretch"` |
| Génération lente (~3 tokens/s) | Le modèle 7B (4,7 Go + contexte) dépasse les 4 Go de VRAM : ~59 % du calcul sur le CPU (`ollama ps`) | Accepté pour la baseline (run complet de 92 min, latence médiane 9,1 s). Pistes : modèle 3B pour itérer, API pour comparer, GPU Colab/Kaggle |

---

## 10. Limites connues et prochaines étapes

Limites de la baseline (attendues, c'est son rôle) :

- **schéma complet dans le prompt** : acceptable sur BIRD (1 663 tokens de prompt au maximum mesuré sur european_football_2) et AdventureWorks (~4 300 tokens), mais pas sur une base de plusieurs centaines de tables → **sélection du schéma (RAG pgvector)** ;
- **aucun exemple** dans le prompt → **exemples dynamiques** (questions/SQL similaires) ;
- **un seul essai** : 92 questions sur 500 (18,4 %) échouent sur une erreur PostgreSQL, dont 47 « column … does not exist » ; une erreur PostgreSQL (« column … does not exist ») est définitive alors que le message suggère souvent la correction → **auto-correction** (3 essais max) ;
- **pas de détection de langue ni de clarification**, pas d'explication en langage naturel, pas de graphique ;
- **schéma sans descriptions ni valeurs d'exemple** : le LLM ne sait pas qu'une colonne `segment` contient `'SME'`, ni ce que signifie une colonne mal nommée (BIRD fournit des descriptions de colonnes dans `database_description/`, non utilisées ici) ;
- **latence** élevée sur cette machine (génération ~3 tokens/s) ;
- comparaison des résultats légèrement plus tolérante que le script officiel (arrondi à 4 décimales) : à garder en tête pour comparer avec des scores publiés ;
- le jeu multilingue FR/EN/darija n'existe pas encore : la baseline n'a été mesurée qu'en anglais (BIRD).

Prochaines étapes (phase 2), chacune mesurée contre ce score avec `eval/run_bird.py` et une nouvelle version de prompt : ablation `--no-evidence` ; RAG sur le schéma ; exemples dynamiques ; auto-correction ; comparaison avec un LLM par API ; construction du jeu multilingue.

---

## 11. Lien avec le rapport

- **Ch5.2 Implémentation** : couche base (4.3 à 4.5), validateur (4.6, avec le schéma de décision), agent (4.10), prompt (4.8, à mettre en annexe).
- **Ch5.3 Interfaces** : CLI et Streamlit (4.13).
- **Ch5.4 Observabilité** : MLflow (4.12, section 9 pour le passage au store SQLite).
- **Ch6 Évaluation** : protocole (4.12 : evidence, comparaison ensembliste, normalisation, limite de lignes), score baseline (section 8) = **première ligne du tableau d'ablations**, premières observations pour l'analyse d'erreurs.
- **Ch3 Sécurité** : défense en profondeur (validateur + rôle + lecture seule + timeout), tests de refus.
- **Ch4 Données** : organisation du dump BIRD mini-dev PostgreSQL et rangement en 11 schémas (4.11).

Captures d'écran à faire (à ranger dans `docs/rapport/captures/`) :

| Fichier | Contenu |
|---|---|
| `ch5_cli_baseline.png` | `uv run python -m askdata.agent "Quels sont les 5 produits les plus vendus ?"` (SQL + tableau) |
| `ch5_streamlit_baseline.png` | Interface Streamlit avec la même question, SQL et tableau visibles |
| `ch5_streamlit_erreur.png` | Interface avec une question qui échoue (message d'erreur lisible) |
| `ch3_validateur_refus.png` | `uv run pytest -v tests/test_sql_validator.py` (refus DROP, UPDATE, DELETE, multi-instructions) |
| `ch4_bird_chargement.png` | Fin de `scripts/load_bird_minidev_pg.py` (tableau des 11 schémas + DELETE refusé) |
| `ch6_bird_run_complet.png` | Bloc « Résultats BIRD mini-dev » en fin de `eval/run_bird.py` (500 questions) |
| `ch6_mlflow_runs.png` | `mlflow ui` : liste des runs de l'expérience `askdata-bird-minidev` |
| `ch6_mlflow_run_detail.png` | Détail du run 500 : paramètres, métriques, artefacts |
