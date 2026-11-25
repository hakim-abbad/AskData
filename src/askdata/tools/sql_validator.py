"""Validation du SQL généré par le LLM, AVANT toute exécution (sqlglot, dialecte postgres).

Règles :
  1. le texte doit être analysable (syntaxe PostgreSQL) ;
  2. exactement UNE instruction (pas de « SELECT 1; DROP TABLE x ») ;
  3. l'instruction doit être une requête de lecture : SELECT, WITH ... SELECT, ou une
     opération ensembliste (UNION / INTERSECT / EXCEPT) de SELECT ;
  4. aucune sous-partie ne doit écrire ou modifier quoi que ce soit (ex. un CTE
     « WITH d AS (DELETE ... RETURNING *) », un SELECT ... INTO, un FOR UPDATE) ;
  5. quelques fonctions système dangereuses sont refusées (pg_sleep, pg_read_file...) ;
  6. si la requête principale n'a pas de LIMIT, on en ajoute un.

C'est la première barrière ; les suivantes sont côté PostgreSQL (rôle SELECT seul,
transaction en lecture seule, statement_timeout). Aucune ne suffit seule.
"""

from __future__ import annotations

import logging

import sqlglot
from pydantic import BaseModel
from sqlglot import exp
from sqlglot.errors import ParseError

DIALECT = "postgres"
logging.getLogger("sqlglot").setLevel(logging.ERROR)  # pas d'avertissements dans la console

# Nœuds qui écrivent, modifient la structure, verrouillent ou sortent du SQL standard
_FORBIDDEN_NODES: dict[type[exp.Expression], str] = {
    exp.Insert: "INSERT",
    exp.Update: "UPDATE",
    exp.Delete: "DELETE",
    exp.Merge: "MERGE",
    exp.Create: "CREATE",
    exp.Drop: "DROP",
    exp.Alter: "ALTER",
    exp.TruncateTable: "TRUNCATE",
    exp.Command: "commande non SQL",
    exp.Into: "SELECT ... INTO (crée une table)",
    exp.Lock: "FOR UPDATE / FOR SHARE (verrou)",
    exp.Grant: "GRANT",
    exp.Set: "SET",
    exp.Transaction: "BEGIN / transaction",
    exp.Commit: "COMMIT",
}

# Fonctions qui peuvent bloquer le serveur, lire des fichiers ou agir sur d'autres sessions
_FORBIDDEN_FUNCTIONS = {
    "pg_sleep", "pg_sleep_for", "pg_sleep_until", "pg_terminate_backend", "pg_cancel_backend",
    "pg_read_file", "pg_read_binary_file", "pg_ls_dir", "pg_stat_file", "lo_import",
    "lo_export", "set_config", "dblink", "dblink_exec", "pg_reload_conf",
    "pg_advisory_lock", "pg_advisory_xact_lock", "txid_current",
}

_READ_ROOTS = (exp.Select, exp.Union, exp.Intersect, exp.Except)


class ValidationResult(BaseModel):
    ok: bool
    sql: str | None = None  # SQL à exécuter (avec LIMIT ajouté si besoin)
    error: str | None = None
    limit_added: bool = False


class SQLValidationError(ValueError):
    """Levée par validate_or_raise() ; le message explique la règle violée."""


def _ko(msg: str) -> ValidationResult:
    return ValidationResult(ok=False, error=msg)


def validate_sql(sql: str, row_limit: int | None = 1000) -> ValidationResult:
    """Vérifie que `sql` est une unique requête de lecture et ajoute un LIMIT si absent.

    Args:
        sql: texte SQL brut (un « ; » final est accepté).
        row_limit: valeur du LIMIT ajouté quand la requête n'en a pas ; None = ne rien ajouter.
    Returns:
        ValidationResult(ok, sql, error, limit_added). Si ok est False, `error` dit pourquoi.
    """
    if not sql or not sql.strip():
        return _ko("Requête vide.")
    try:
        statements = [s for s in sqlglot.parse(sql, read=DIALECT) if s is not None]
    except ParseError as exc:
        first = exc.errors[0]["description"] if exc.errors else str(exc)
        return _ko(f"SQL invalide (syntaxe) : {first}")
    except Exception as exc:  # sqlglot peut lever d'autres erreurs sur du texte très abîmé
        return _ko(f"SQL invalide : {exc}")

    if not statements:
        return _ko("Requête vide.")
    if len(statements) > 1:
        return _ko(f"Une seule instruction est autorisée ({len(statements)} trouvées).")

    tree = statements[0]
    for node in tree.walk():
        for node_type, label in _FORBIDDEN_NODES.items():
            if isinstance(node, node_type):
                return _ko(f"Instruction interdite : {label}. Seules les lectures "
                           "(SELECT / WITH) sont autorisées.")
        if isinstance(node, exp.Func):
            name = (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).lower()
            if name in _FORBIDDEN_FUNCTIONS:
                return _ko(f"Fonction interdite : {name}().")

    if not isinstance(tree, _READ_ROOTS):
        return _ko(f"Ce n'est pas une requête SELECT / WITH (type reconnu : {tree.key.upper()}). "
                   "Seules les lectures sont autorisées.")

    if row_limit is not None and tree.args.get("limit") is None and tree.args.get("fetch") is None:
        tree = tree.limit(row_limit, copy=True)
        return ValidationResult(ok=True, sql=tree.sql(dialect=DIALECT), limit_added=True)

    # Pas de modification : on garde le texte d'origine (sans « ; » final) pour ne rien altérer
    return ValidationResult(ok=True, sql=sql.strip().rstrip(";").strip())


def validate_or_raise(sql: str, row_limit: int | None = 1000) -> str:
    """Variante qui lève SQLValidationError ; renvoie le SQL prêt à exécuter."""
    res = validate_sql(sql, row_limit)
    if not res.ok:
        raise SQLValidationError(res.error)
    return res.sql
