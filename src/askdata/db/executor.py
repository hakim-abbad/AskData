"""Exécution d'une requête en lecture seule, avec limite de lignes et temps mesuré."""

from __future__ import annotations

import time
from typing import Any

import psycopg
from pydantic import BaseModel, Field


class ExecutionResult(BaseModel):
    ok: bool
    columns: list[str] = Field(default_factory=list)
    rows: list[tuple[Any, ...]] = Field(default_factory=list)
    truncated: bool = False  # True si la requête renvoyait plus de row_limit lignes
    error: str | None = None
    latency_s: float = 0.0


def execute_query(conn: psycopg.Connection, sql: str, row_limit: int = 1000) -> ExecutionResult:
    """Exécute `sql` et renvoie au plus `row_limit` lignes.

    La connexion doit venir de askdata.db.connection.connect() : lecture seule et
    statement_timeout y sont déjà imposés. On lit row_limit + 1 lignes pour savoir si le
    résultat a été tronqué, sans jamais rapatrier une table entière en mémoire.
    Les erreurs PostgreSQL (syntaxe, colonne inconnue, timeout...) ne lèvent pas
    d'exception : elles sont renvoyées dans `error` pour être affichées ou corrigées.
    """
    t0 = time.perf_counter()
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
            if cur.description is None:  # ne devrait pas arriver après validation
                return ExecutionResult(ok=False, error="La requête ne renvoie pas de lignes.",
                                       latency_s=time.perf_counter() - t0)
            columns = [d.name for d in cur.description]
            rows = cur.fetchmany(row_limit + 1)
    except psycopg.errors.QueryCanceled:
        return ExecutionResult(ok=False,
                               error="Délai dépassé (statement_timeout) : requête annulée.",
                               latency_s=time.perf_counter() - t0)
    except psycopg.Error as exc:
        msg = (exc.diag.message_primary or str(exc)).strip()
        if exc.diag.message_hint:
            msg += f" (indice : {exc.diag.message_hint})"
        return ExecutionResult(ok=False, error=f"Erreur PostgreSQL : {msg}",
                               latency_s=time.perf_counter() - t0)
    truncated = len(rows) > row_limit
    return ExecutionResult(ok=True, columns=columns, rows=[tuple(r) for r in rows[:row_limit]],
                           truncated=truncated, latency_s=time.perf_counter() - t0)
