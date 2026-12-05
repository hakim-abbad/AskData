"""Diagnostic enrichi d'une erreur SQL, pour la boucle d'auto-correction de l'agent.

Quand une requête échoue (refus du validateur ou erreur PostgreSQL), on ne renvoie pas
seulement le message brut au LLM : on y ajoute des pistes de correction concrètes.

  * colonne ou table inexistante  -> noms existants les plus proches dans le schéma ;
  * fonction d'un autre dialecte  -> équivalent PostgreSQL (strftime -> EXTRACT / TO_CHAR...) ;
  * division par zéro, GROUP BY, colonne ambiguë, types incompatibles -> règle à appliquer.

Fonctions pures (aucun accès à la base ni au LLM) : testables unitairement.
"""

from __future__ import annotations

import difflib
import re

from askdata.db.schema import DatabaseSchema

# Fonctions SQLite / MySQL que les modèles écrivent souvent, et leur équivalent PostgreSQL
DIALECT_FUNCTIONS: dict[str, str] = {
    "strftime": "EXTRACT(YEAR FROM col) / TO_CHAR(col, 'YYYY-MM') (pas de strftime en PostgreSQL)",
    "julianday": "soustraire deux dates (col1 - col2) ou EXTRACT(EPOCH FROM ...)",
    "datediff": "col1 - col2 (dates) ou AGE(col1, col2)",
    "date_format": "TO_CHAR(col, 'YYYY-MM-DD')",
    "ifnull": "COALESCE(col, valeur)",
    "iif": "CASE WHEN condition THEN a ELSE b END",
    "instr": "POSITION('x' IN col) ou STRPOS(col, 'x')",
    "group_concat": "STRING_AGG(col::text, ',')",
    "year": "EXTRACT(YEAR FROM col)",
    "month": "EXTRACT(MONTH FROM col)",
    "day": "EXTRACT(DAY FROM col)",
    "substring_index": "SPLIT_PART(col, 'sep', n)",
}


def _close(name: str, candidates: list[str], n: int = 3) -> list[str]:
    return difflib.get_close_matches(name.lower(), candidates, n=n, cutoff=0.6)


def _column_suggestions(column: str, schema: DatabaseSchema | None) -> list[str]:
    """Colonnes existantes proches de `column` (qui peut être « alias.colonne »)."""
    if schema is None:
        return []
    bare = column.split(".")[-1].strip('"').lower()
    owners = [f"{t.name}.{c.name}" for t in schema.tables for c in t.columns
              if c.name.lower() == bare]
    if owners:  # la colonne existe, mais dans une autre table que celle visée
        return [f"la colonne {bare} existe dans : " + ", ".join(owners[:5])]
    names = sorted({c.name.lower() for t in schema.tables for c in t.columns})
    close = _close(bare, names)
    out = []
    for name in close:
        tables = [t.name for t in schema.tables
                  if any(c.name.lower() == name for c in t.columns)]
        out.append(f"{name} (table {', '.join(tables[:3])})")
    return [f"colonnes proches de {bare} : " + "; ".join(out)] if out else []


def _table_suggestions(table: str, schema: DatabaseSchema | None) -> list[str]:
    if schema is None:
        return []
    bare = table.split(".")[-1].strip('"').lower()
    close = _close(bare, sorted({t.name.lower() for t in schema.tables}))
    return [f"tables proches de {bare} : " + ", ".join(close)] if close else []


def repair_hints(error: str | None, sql: str | None = None,
                 schema: DatabaseSchema | None = None) -> list[str]:
    """Pistes de correction pour une erreur donnée (liste vide si rien de précis à dire)."""
    msg = error or ""
    low = msg.lower()
    hints: list[str] = []

    if m := re.search(r'column "?([\w."]+?)"? does not exist', msg, re.IGNORECASE):
        hints.append("N'utilise que des colonnes présentes dans le schéma.")
        hints += _column_suggestions(m.group(1), schema)
    if m := re.search(r'relation "?([\w."]+?)"? does not exist', msg, re.IGNORECASE):
        hints.append("N'utilise que des tables présentes dans le schéma.")
        hints += _table_suggestions(m.group(1), schema)
    if "missing from-clause" in low:
        hints.append("Chaque alias utilisé doit être déclaré dans FROM ou JOIN.")

    if m := re.search(r"function (\w+)\(", msg, re.IGNORECASE):
        fn = m.group(1).lower()
        if fn in DIALECT_FUNCTIONS:
            hints.append(f"{fn} n'existe pas en PostgreSQL : utilise {DIALECT_FUNCTIONS[fn]}.")
        elif fn == "round":
            hints.append("ROUND(x, n) exige un numeric : écris ROUND(x::numeric, n), "
                         "ou n'arrondis pas si la question ne le demande pas.")
        else:
            hints.append(f"Vérifie le nom et les types des arguments de {fn} "
                         "(ajoute un CAST explicite si besoin).")
    elif "operator does not exist" in low or "invalid input syntax" in low:
        hints.append("Types incompatibles : ajoute un CAST explicite (col::integer, col::text, "
                     "col::date) des deux côtés de la comparaison.")

    if "division by zero" in low:
        hints.append("Protège le dénominateur : x / NULLIF(y, 0).")
    if "must appear in the group by" in low or "aggregate function" in low:
        hints.append("Toute colonne du SELECT non agrégée doit figurer dans le GROUP BY ; "
                     "sinon agrège-la (MAX, COUNT...) ou utilise une sous-requête.")
    if "is ambiguous" in low:
        hints.append("Préfixe la colonne par l'alias de sa table (t1.col).")
    if re.search(r"limit\s+\d+\s*,\s*\d+", sql or "", re.IGNORECASE):
        hints.append("PostgreSQL n'accepte pas LIMIT a, b : écris LIMIT b OFFSET a.")
    if "syntax" in low or "expected" in low or "unexpected" in low:
        hints.append("Erreur de syntaxe : réécris la requête en SQL PostgreSQL standard, "
                     "une seule instruction.")
    return hints
