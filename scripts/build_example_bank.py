"""Construit la banque d'exemples dynamiques (phase 2d) dans PostgreSQL + pgvector.

Étapes :
  1. lit Spider train (8 659 questions) et convertit chaque requête SQLite en PostgreSQL
     (sqlglot) ; les requêtes non convertibles et les doublons sont écartés ;
  2. encode chaque question avec le modèle d'embeddings (EMBEDDING_MODEL, multilingue) ;
  3. crée la base `askdata_rag` (propriétaire askdata_admin), l'extension vector, la table
     `examples (question, sql, db_id, source, embedding vector(384))` et un index HNSW
     (distance cosinus) ;
  4. donne à askdata_reader le droit de lire la table, et rien d'autre ;
  5. vérifie une recherche avec le rôle lecteur.

Seul Spider **train** est utilisé : BIRD (mini-dev) et le jeu multilingue servent à
l'évaluation, les mettre dans la banque donnerait à l'agent les réponses de l'examen.

Usage :
  uv run python scripts/build_example_bank.py            # construit (ou ne fait rien si déjà là)
  uv run python scripts/build_example_bank.py --force    # reconstruit la table
  uv run python scripts/build_example_bank.py --limit 500   # essai rapide
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import ROOT, load_env  # noqa: E402

CONTAINER = "askdata-postgres"
DEMO_QUESTIONS = (
    "Quels sont les 5 produits les plus vendus ?",
    "How many employees work in each department?",
    "شحال من كليان عندنا ف كل بلاد؟",
)


def collect_pairs(limit: int | None) -> tuple[list[dict], dict[str, int]]:
    """Paires (question, SQL PostgreSQL) de Spider train, sans doublon."""
    from askdata.rag.spider import load_train, to_postgres

    items = load_train()
    seen: set[str] = set()
    pairs, skipped = [], {"conversion impossible": 0, "doublon": 0}
    for it in items:
        key = " ".join(it["question"].lower().split())
        if key in seen:
            skipped["doublon"] += 1
            continue
        sql = to_postgres(it["query"])
        if not sql:
            skipped["conversion impossible"] += 1
            continue
        seen.add(key)
        pairs.append({"question": it["question"].strip(), "sql": sql, "db_id": it["db_id"],
                      "source": "spider_train"})
    if limit:
        pairs = pairs[:limit]
    return pairs, {"lues": len(items), **skipped}


def pg(env: dict, db: str, user: str = "ASKDATA_ADMIN"):
    import psycopg

    host = env.get("POSTGRES_HOST", "localhost")
    return psycopg.connect(host="127.0.0.1" if host == "localhost" else host,
                           port=int(env.get("POSTGRES_PORT", 5432)), dbname=db,
                           user=env[f"{user}_USER"], password=env[f"{user}_PASSWORD"],
                           autocommit=True, connect_timeout=10)


def create_extension(env: dict, db: str) -> None:
    """CREATE EXTENSION vector : par l'admin si PostgreSQL l'autorise, sinon par le
    super-utilisateur du conteneur (comme pour adventureworks au premier démarrage)."""
    import psycopg

    try:
        with pg(env, db) as c:
            c.execute("CREATE EXTENSION IF NOT EXISTS vector")
        return
    except psycopg.errors.InsufficientPrivilege:
        pass
    cmd = ["docker", "exec", "-i", "-e", f"PGPASSWORD={env['POSTGRES_PASSWORD']}", CONTAINER,
           "psql", "-h", "127.0.0.1", "-U", env["POSTGRES_USER"], "-d", db,
           "-v", "ON_ERROR_STOP=1", "-c", "CREATE EXTENSION IF NOT EXISTS vector;"]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        sys.exit(f"[erreur] CREATE EXTENSION vector : {res.stderr.strip()}")


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--force", action="store_true", help="reconstruit la table si elle existe")
    p.add_argument("--limit", type=int, default=None, help="n'encoder que N exemples (essai)")
    args = p.parse_args()

    from pgvector.psycopg import register_vector

    from askdata.config import get_settings
    from askdata.rag import ExampleRetriever
    from askdata.rag.embeddings import Embedder

    env = load_env(ROOT / ".env")
    settings = get_settings()
    db, admin, reader = settings.rag_db, env["ASKDATA_ADMIN_USER"], env["ASKDATA_READER_USER"]

    # 1. Base et extension
    with pg(env, env["ASKDATA_DB"]) as c:
        exists = c.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db,)).fetchone()
        if not exists:
            c.execute(f'CREATE DATABASE "{db}" OWNER "{admin}"')
            print(f"[ok] base {db} créée")
    create_extension(env, db)

    with pg(env, db) as c:
        has_table = c.execute("SELECT to_regclass('public.examples') IS NOT NULL").fetchone()[0]
        n_rows = c.execute("SELECT count(*) FROM examples").fetchone()[0] if has_table else 0
    if has_table and n_rows and not args.force:
        print(f"[ok] la banque existe déjà ({n_rows} exemples) : rien à faire (--force pour "
              "la reconstruire)")
    else:
        # 2. Données
        t0 = time.perf_counter()
        pairs, stats = collect_pairs(args.limit)
        print(f"[ok] Spider train : {stats['lues']} questions lues, "
              f"{stats['doublon']} doublons et {stats['conversion impossible']} requêtes "
              f"non convertibles écartés -> {len(pairs)} exemples")
        embedder = Embedder(settings.embedding_model, device=settings.embedding_device)
        print(f"[..] encodage avec {settings.embedding_model} (premier usage : "
              "téléchargement du modèle, ~470 Mo)")
        vecs = embedder.encode([x["question"] for x in pairs])
        dim = vecs.shape[1]
        print(f"[ok] {len(pairs)} vecteurs de dimension {dim} en "
              f"{time.perf_counter() - t0:.0f} s")

        # 3. Table, données, index
        with pg(env, db) as c:
            register_vector(c)
            c.execute("DROP TABLE IF EXISTS examples, bank_info")
            c.execute(f"""CREATE TABLE examples (
                id serial PRIMARY KEY, question text NOT NULL, sql text NOT NULL,
                db_id text NOT NULL, source text NOT NULL, embedding vector({dim}) NOT NULL)""")
            with c.cursor() as cur:
                cur.executemany(
                    "INSERT INTO examples (question, sql, db_id, source, embedding) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    [(x["question"], x["sql"], x["db_id"], x["source"], v)
                     for x, v in zip(pairs, vecs, strict=True)])
            c.execute("CREATE INDEX examples_embedding_hnsw ON examples "
                      "USING hnsw (embedding vector_cosine_ops)")
            c.execute("CREATE TABLE bank_info (key text PRIMARY KEY, value text NOT NULL)")
            c.execute("INSERT INTO bank_info VALUES (%s, %s), (%s, %s), (%s, %s), (%s, %s)",
                      ("embedding_model", settings.embedding_model, "dimension", str(dim),
                       "n_examples", str(len(pairs)),
                       "built_at", datetime.now().isoformat(timespec="seconds")))
            c.execute("ANALYZE examples")
        print(f"[ok] table examples remplie et indexée (HNSW, cosinus) dans {db}")

    # 4. Droits : le lecteur ne fait que lire
    with pg(env, db) as c:
        c.execute(f'REVOKE ALL ON DATABASE "{db}" FROM PUBLIC')
        c.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        c.execute(f'GRANT CONNECT ON DATABASE "{db}" TO "{reader}"')
        c.execute(f'GRANT USAGE ON SCHEMA public TO "{reader}"')
        c.execute(f'GRANT SELECT ON examples, bank_info TO "{reader}"')
    print(f"[ok] {reader} : SELECT seulement sur examples et bank_info")

    # 5. Vérification avec le rôle lecteur
    retriever = ExampleRetriever(settings)
    print(f"\nVérification (rôle {reader}, {retriever.size} exemples) :")
    for q in DEMO_QUESTIONS:
        t = time.perf_counter()
        found = retriever.search(q, 3)
        print(f"\n  « {q} »  ({(time.perf_counter() - t) * 1000:.0f} ms)")
        for ex in found:
            print(f"    d={ex.distance:.3f}  [{ex.db_id}] {ex.question}")
    retriever.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
