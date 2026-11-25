"""Accès à PostgreSQL : connexion lecture seule, extraction du schéma, exécution."""

from askdata.db.connection import connect
from askdata.db.executor import ExecutionResult, execute_query
from askdata.db.schema import DatabaseSchema, extract_schema, render_schema

__all__ = ["connect", "execute_query", "ExecutionResult", "DatabaseSchema", "extract_schema",
           "render_schema"]
