"""Extraction automatique du schéma d'une base PostgreSQL et rendu texte compact pour le prompt.

On lit le catalogue système (pg_catalog) plutôt qu'information_schema : il donne directement
les types formatés, les clés primaires et les clés étrangères (y compris composites), et
il ne montre que ce que le rôle connecté a le droit de voir.
"""

from __future__ import annotations

import re

import psycopg
from pydantic import BaseModel, Field

SYSTEM_SCHEMAS = ("pg_catalog", "information_schema", "pg_toast")
_SIMPLE_IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")
# Mots réservés de PostgreSQL : un identifiant qui porte ce nom (ex. la colonne "group" de
# sales.salesterritory) doit être entre guillemets, sinon la requête est invalide.
RESERVED_WORDS = frozenset("""
all analyse analyze and any array as asc asymmetric both case cast check collate column
constraint create current_catalog current_date current_role current_time current_timestamp
current_user default deferrable desc distinct do else end except false fetch for foreign from
grant group having in initially intersect into lateral leading limit localtime localtimestamp
not null offset on only or order placing primary references returning select session_user
some symmetric system_user table then to trailing true union unique user using variadic when
where window with
""".split())
_TYPE_ALIASES = {
    "character varying": "varchar",
    "timestamp without time zone": "timestamp",
    "timestamp with time zone": "timestamptz",
    "double precision": "float8",
    "character": "char",
    "boolean": "bool",
}


class Column(BaseModel):
    name: str
    type: str
    nullable: bool = True
    description: str | None = None      # rempli par askdata.db.enrichment (optionnel)
    examples: list[str] = Field(default_factory=list)  # valeurs réellement stockées
    examples_complete: bool = False     # True = toutes les valeurs distinctes sont listées


class ForeignKey(BaseModel):
    columns: list[str]
    ref_schema: str
    ref_table: str
    ref_columns: list[str]


class Table(BaseModel):
    schema_name: str
    name: str
    description: str | None = None      # commentaire de la table (sélection du schéma)
    columns: list[Column] = Field(default_factory=list)
    primary_key: list[str] = Field(default_factory=list)
    foreign_keys: list[ForeignKey] = Field(default_factory=list)

    @property
    def full_name(self) -> str:
        return f"{self.schema_name}.{self.name}"


class DatabaseSchema(BaseModel):
    database: str
    tables: list[Table]

    def table(self, name: str) -> Table:
        for t in self.tables:
            if name in (t.name, t.full_name):
                return t
        raise KeyError(name)


# --- Requêtes catalogue -------------------------------------------------------------------

_Q_COLUMNS = """
SELECT n.nspname, c.relname, a.attname,
       -- un domaine (ex. "Name" dans AdventureWorks) est remplacé par son type de base
       CASE WHEN t.typtype = 'd' THEN format_type(t.typbasetype, t.typtypmod)
            ELSE format_type(a.atttypid, a.atttypmod) END,
       NOT a.attnotnull
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
JOIN pg_type t ON t.oid = a.atttypid
WHERE c.relkind IN ('r', 'p')                       -- tables ordinaires et partitionnées
  AND n.nspname <> ALL(%(excluded)s)
  AND (%(schemas)s::text[] IS NULL OR n.nspname = ANY(%(schemas)s))
  AND has_table_privilege(c.oid, 'SELECT')          -- seulement ce que l'agent peut lire
ORDER BY n.nspname, c.relname, a.attnum
"""

# Une ligne par contrainte ; les colonnes sont remises dans l'ordre de la contrainte
_Q_CONSTRAINTS = """
SELECT n.nspname, c.relname, con.contype,
       ARRAY(SELECT a.attname FROM unnest(con.conkey) WITH ORDINALITY k(attnum, i)
             JOIN pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = k.attnum
             ORDER BY k.i),
       rn.nspname, rc.relname,
       ARRAY(SELECT a.attname FROM unnest(con.confkey) WITH ORDINALITY k(attnum, i)
             JOIN pg_attribute a ON a.attrelid = con.confrelid AND a.attnum = k.attnum
             ORDER BY k.i)
FROM pg_constraint con
JOIN pg_class c ON c.oid = con.conrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
LEFT JOIN pg_class rc ON rc.oid = con.confrelid
LEFT JOIN pg_namespace rn ON rn.oid = rc.relnamespace
WHERE con.contype IN ('p', 'f')
  AND n.nspname <> ALL(%(excluded)s)
  AND (%(schemas)s::text[] IS NULL OR n.nspname = ANY(%(schemas)s))
ORDER BY n.nspname, c.relname, con.conname
"""


def extract_schema(conn: psycopg.Connection, schemas: list[str] | None = None) -> DatabaseSchema:
    """Lit tables, colonnes, types, clés primaires et étrangères.

    Args:
        conn: connexion ouverte (rôle lecteur).
        schemas: schémas à inclure ; None = tous sauf les schémas système.
    Returns:
        DatabaseSchema avec les tables triées par schéma puis par nom.
    """
    params = {"excluded": list(SYSTEM_SCHEMAS), "schemas": schemas}
    tables: dict[tuple[str, str], Table] = {}
    with conn.cursor() as cur:
        for nsp, rel, col, typ, nullable in cur.execute(_Q_COLUMNS, params):
            t = tables.setdefault((nsp, rel), Table(schema_name=nsp, name=rel))
            t.columns.append(Column(name=col, type=typ, nullable=nullable))
        for nsp, rel, kind, cols, rnsp, rrel, rcols in cur.execute(_Q_CONSTRAINTS, params):
            t = tables.get((nsp, rel))
            if t is None:
                continue
            if kind == "p":
                t.primary_key = list(cols)
            else:
                t.foreign_keys.append(ForeignKey(columns=list(cols), ref_schema=rnsp,
                                                 ref_table=rrel, ref_columns=list(rcols)))
    return DatabaseSchema(database=conn.info.dbname, tables=list(tables.values()))


# --- Rendu texte ---------------------------------------------------------------------------

def quote_ident(name: str) -> str:
    """Ajoute des guillemets seulement si PostgreSQL l'exige (majuscules, espaces, etc.)."""
    if _SIMPLE_IDENT.match(name) and name not in RESERVED_WORDS:
        return name
    return '"' + name.replace('"', '""') + '"'


def short_type(pg_type: str) -> str:
    """Raccourcit les types verbeux (character varying(50) -> varchar(50)) : moins de tokens."""
    for long, short in _TYPE_ALIASES.items():
        if pg_type.startswith(long):
            return short + pg_type[len(long):]
    return pg_type


def _annotation(c: Column) -> str | None:
    """« -- col: description ; values: 'a', 'b' » pour une colonne enrichie, sinon None."""
    parts = []
    if c.description:
        parts.append(c.description)
    if c.examples:
        vals = ", ".join("'" + v.replace("'", "''") + "'" for v in c.examples)
        parts.append(("values: " if c.examples_complete else "e.g. ") + vals)
    return f"  -- {quote_ident(c.name)}: " + " ; ".join(parts) if parts else None


def render_schema(schema: DatabaseSchema, qualify: bool = True, annotate: bool = False) -> str:
    """Rend le schéma en texte compact, une table par bloc :

        sales.customer (customerid integer PK, personid integer, territoryid integer)
          FK: territoryid -> sales.salesterritory(territoryid)

    Args:
        qualify: préfixer les tables par leur schéma (True pour adventureworks qui a
            plusieurs schémas ; False pour BIRD où search_path pointe sur la base).
        annotate: ajouter une ligne « -- colonne: description ; valeurs » pour chaque
            colonne enrichie (voir askdata.db.enrichment).
    """

    def tname(s: str, n: str) -> str:
        return f"{quote_ident(s)}.{quote_ident(n)}" if qualify else quote_ident(n)

    blocks = []
    for t in schema.tables:
        pk = set(t.primary_key)
        cols = ", ".join(
            f"{quote_ident(c.name)} {short_type(c.type)}"
            + (" PK" if c.name in pk and len(pk) == 1 else "")
            for c in t.columns
        )
        lines = [f"{tname(t.schema_name, t.name)} ({cols})"]
        if len(pk) > 1:
            lines.append("  PK: (" + ", ".join(quote_ident(c) for c in t.primary_key) + ")")
        for fk in t.foreign_keys:
            src = ", ".join(quote_ident(c) for c in fk.columns)
            dst = ", ".join(quote_ident(c) for c in fk.ref_columns)
            lines.append(f"  FK: {src} -> {tname(fk.ref_schema, fk.ref_table)}({dst})")
        if annotate:
            lines += [a for c in t.columns if (a := _annotation(c))]
        blocks.append("\n".join(lines))
    return "\n".join(blocks)
