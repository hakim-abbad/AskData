"""Enrichissement du schéma envoyé au LLM : descriptions et valeurs réelles des colonnes.

L'analyse d'erreurs (documentation/02) a montré que le modèle se trompe de colonne
(`ownerdisplayname` au lieu de la jointure vers `users`) et invente des valeurs de filtre
(`'IL'` au lieu de `'Illinois'`). On ajoute donc au schéma, colonne par colonne :

  * une **description**, depuis deux sources :
      - les commentaires PostgreSQL (`COMMENT ON COLUMN`, lus dans le catalogue) : marche
        pour toute base documentée, comme AdventureWorks ;
      - les fichiers `database_description/*.csv` fournis par BIRD avec chaque base ;
  * des **valeurs d'exemple** lues dans la base pour les colonnes texte courtes : toutes
    les valeurs si la colonne en a peu (catégories), sinon quelques exemples.

Tout est calculé une seule fois, à la création de l'agent.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

import psycopg

from askdata.db.schema import DatabaseSchema, quote_ident

TEXT_TYPES = ("character varying", "varchar", "text", "character", "char", "bpchar")
MAX_CATEGORIES = 10      # au plus 10 valeurs distinctes : on les liste toutes
N_EXAMPLES = 3           # sinon, 3 exemples
MAX_VALUE_LEN = 40       # valeurs plus longues ignorées (textes libres)
SAMPLE_ROWS = 50_000     # valeurs cherchées dans les 50 000 premières lignes (rapidité)
MAX_DESC_LEN = 160
SKIP_COLUMNS = {"rowguid", "modifieddate"}  # colonnes techniques, sans intérêt pour le LLM
# Commentaires PostgreSQL gardés : ceux qui donnent un codage (« 1 = Approved ») ou une formule
_INFORMATIVE = re.compile(r"=|computed as|\bpercentage\b|\bin (days|hours|kg|lb)", re.IGNORECASE)
# Exemples non exhaustifs gardés seulement pour les colonnes « nom » (noms propres, villes...)
_NAME_LIKE = re.compile(r"name|city|title|type|description|category", re.IGNORECASE)
# Descriptions qui répètent ce que disent déjà les lignes PK / FK du schéma
_REDUNDANT = re.compile(r"^(primary key|foreign key|clustered index|date and time the record"
                        r"|rowguidcol)", re.IGNORECASE)

_Q_COMMENTS = """
SELECT n.nspname, c.relname, a.attname, d.description
FROM pg_description d
JOIN pg_class c ON c.oid = d.objoid
JOIN pg_namespace n ON n.oid = c.relnamespace
JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum = d.objsubid
WHERE d.objsubid > 0 AND (%(schemas)s::text[] IS NULL OR n.nspname = ANY(%(schemas)s))
"""


def _clean(text: str | None, limit: int = MAX_DESC_LEN) -> str:
    text = re.sub(r"\s+", " ", (text or "").replace("﻿", "")).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _columns_index(schema: DatabaseSchema) -> dict[tuple[str, str], object]:
    return {(t.name.lower(), c.name.lower()): c for t in schema.tables for c in t.columns}


def add_pg_comments(conn: psycopg.Connection, schema: DatabaseSchema) -> int:
    """Copie les commentaires PostgreSQL utiles (codages, formules) dans `description`.

    Les commentaires génériques (« Tax amount. », « Primary key… ») sont ignorés : ils
    allongent le prompt sans rien apprendre au modèle que le nom de la colonne ne dise déjà.
    """
    schemas = sorted({t.schema_name for t in schema.tables}) or None
    by_name = {(t.schema_name, t.name, c.name): c for t in schema.tables for c in t.columns}
    n = 0
    for nsp, rel, col, desc in conn.execute(_Q_COMMENTS, {"schemas": schemas}):
        c = by_name.get((nsp, rel, col))
        if c is None or not desc or col in SKIP_COLUMNS:
            continue
        desc = _clean(re.sub(r"\s*Foreign key to [\w.]+\.?", "", desc))
        if desc and not _REDUNDANT.match(desc) and _INFORMATIVE.search(desc):
            c.description = desc
            n += 1
    return n


_Q_TABLE_COMMENTS = """
SELECT n.nspname, c.relname, d.description
FROM pg_description d
JOIN pg_class c ON c.oid = d.objoid AND d.objsubid = 0 AND c.relkind IN ('r', 'p')
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE %(schemas)s::text[] IS NULL OR n.nspname = ANY(%(schemas)s)
"""


def add_table_comments(conn: psycopg.Connection, schema: DatabaseSchema) -> int:
    """Copie le commentaire PostgreSQL de chaque table dans `Table.description`.

    Il n'est pas affiché dans le prompt : il sert à la sélection du schéma (askdata.rag),
    pour décrire la table en mots (« General sales order information »).
    """
    schemas = sorted({t.schema_name for t in schema.tables}) or None
    by_name = {(t.schema_name, t.name): t for t in schema.tables}
    n = 0
    for nsp, rel, desc in conn.execute(_Q_TABLE_COMMENTS, {"schemas": schemas}):
        t = by_name.get((nsp, rel))
        if t is not None and desc:
            t.description = _clean(desc)
            n += 1
    return n


def _read_csv(path: Path) -> list[dict[str, str]]:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            with path.open(encoding=enc, newline="") as f:
                return list(csv.DictReader(f))
        except UnicodeDecodeError:
            continue
    return []


def add_bird_descriptions(schema: DatabaseSchema, desc_dir: Path) -> int:
    """Lit les CSV `database_description` de BIRD (un fichier par table).

    Colonnes utilisées : original_column_name, column_description, value_description.
    La description n'est gardée que si elle apporte plus que le nom de la colonne.
    """
    if not desc_dir or not desc_dir.is_dir():
        return 0
    index = _columns_index(schema)
    n = 0
    for path in sorted(desc_dir.glob("*.csv")):
        table = path.stem.lower()
        for row in _read_csv(path):
            row = {(k or "").strip().lower(): (v or "") for k, v in row.items()}
            col = index.get((table, row.get("original_column_name", "").strip().lower()))
            if col is None:
                continue
            desc = _clean(row.get("column_description"))
            values = _clean(row.get("value_description"))
            norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())  # noqa: E731
            parts = []
            if desc and norm(desc) != norm(col.name):
                parts.append(desc)
            if values:
                parts.append(f"({values})")
            if parts:
                col.description = _clean(" ".join(parts))
                n += 1
    return n


def add_sample_values(conn: psycopg.Connection, schema: DatabaseSchema) -> int:
    """Ajoute des valeurs réellement stockées aux colonnes texte courtes. Renvoie leur nombre.

    Colonne à peu de valeurs (≤ 10, ex. couleur) : toutes les valeurs. Colonne « nom » (nom,
    ville, titre…) : 3 exemples. Autres colonnes (codes, numéros) : rien.
    """
    n = 0
    for t in schema.tables:
        table = f"{quote_ident(t.schema_name)}.{quote_ident(t.name)}"
        for c in t.columns:
            if not c.type.lower().startswith(TEXT_TYPES) or c.name in SKIP_COLUMNS:
                continue
            col = quote_ident(c.name)
            sql = (f"SELECT DISTINCT {col}::text FROM (SELECT {col} FROM {table} "
                   f"WHERE {col} IS NOT NULL LIMIT {SAMPLE_ROWS}) AS s "
                   f"ORDER BY 1 LIMIT {MAX_CATEGORIES + 1}")
            try:
                values = [r[0] for r in conn.execute(sql).fetchall()]
            except psycopg.Error:
                continue
            values = [v.strip() for v in values if v and len(v) <= MAX_VALUE_LEN]
            if not values:
                continue
            if len(values) <= MAX_CATEGORIES:
                c.examples, c.examples_complete = values, True
            elif _NAME_LIKE.search(c.name):
                c.examples, c.examples_complete = values[:N_EXAMPLES], False
            else:
                continue
            n += 1
    return n


def enrich_schema(conn: psycopg.Connection, schema: DatabaseSchema,
                  descriptions_dir: Path | None = None, values: bool = True) -> dict[str, int]:
    """Applique les trois enrichissements ; renvoie le nombre de colonnes touchées par chacun."""
    stats = {"pg_comments": add_pg_comments(conn, schema),
             "bird_descriptions": add_bird_descriptions(schema, descriptions_dir)
             if descriptions_dir else 0,
             "sample_values": add_sample_values(conn, schema) if values else 0}
    return stats
