"""Agent baseline : question + schéma COMPLET -> LLM -> SQL -> validation -> exécution.

Volontairement minimal (point de départ du tableau d'ablations) : pas de sélection de
schéma, pas d'exemples, pas d'auto-correction, pas de clarification, pas de détection
de langue. Un seul appel LLM par question.
"""

from __future__ import annotations

import time

import psycopg

from askdata.agent import llm
from askdata.agent.models import AgentResult
from askdata.agent.prompts import load_prompt
from askdata.agent.sql_extract import extract_sql
from askdata.config import Settings, get_settings
from askdata.db import connect, execute_query, extract_schema, render_schema
from askdata.tools.sql_validator import validate_sql

PROMPT_VERSION = "baseline_v1"


class BaselineAgent:
    """Agent Text-to-SQL baseline sur une base (ou un schéma) donné.

    Args:
        dbname: base PostgreSQL (défaut : ASKDATA_DB = adventureworks).
        schemas: schémas à décrire au LLM ; None = tous ceux que le lecteur peut lire.
        search_path: fixé sur la connexion (BIRD : le schéma de la base de la question).
        qualify: noms de tables préfixés par leur schéma dans le prompt.
        conn: connexion déjà ouverte (réutilisée, non fermée par l'agent).
    """

    def __init__(self, dbname: str | None = None, schemas: list[str] | None = None,
                 search_path: str | None = None, qualify: bool = True,
                 settings: Settings | None = None, prompt_version: str = PROMPT_VERSION,
                 model: str | None = None, row_limit: int | None = None,
                 conn: psycopg.Connection | None = None):
        self.settings = settings or get_settings()
        self.model = model or self.settings.llm_model
        self.row_limit = row_limit or self.settings.row_limit
        self.prompt = load_prompt(prompt_version)
        self._own_conn = conn is None
        self.conn = conn or connect(dbname, search_path=search_path, settings=self.settings)
        self.schema = extract_schema(self.conn, schemas)
        self.schema_text = render_schema(self.schema, qualify=qualify)

    def close(self) -> None:
        if self._own_conn:
            self.conn.close()

    def __enter__(self) -> BaselineAgent:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def build_messages(self, question: str, evidence: str | None = None) -> list[dict]:
        evidence_block = f"\nHint (domain knowledge): {evidence.strip()}\n" if evidence else ""
        return self.prompt.messages(schema=self.schema_text, question=question.strip(),
                                    evidence_block=evidence_block)

    def run(self, question: str, evidence: str | None = None) -> AgentResult:
        """Répond à une question. Ne lève jamais d'exception : l'échec est dans `status`."""
        t0 = time.perf_counter()
        base = {"question": question, "model": self.model, "prompt_version": self.prompt.version}

        # 1. Génération
        try:
            resp = llm.complete(self.build_messages(question, evidence), self.settings, self.model)
        except llm.LLMError as exc:
            return AgentResult(**base, status="llm_error", error=str(exc),
                               latency_s=time.perf_counter() - t0)
        base |= {"raw_llm_output": resp.text, "llm_latency_s": resp.latency_s,
                 "prompt_tokens": resp.prompt_tokens, "completion_tokens": resp.completion_tokens}

        # 2. Extraction du SQL dans la réponse
        sql = extract_sql(resp.text)
        if not sql:
            return AgentResult(**base, status="no_sql",
                               error="Le modèle n'a renvoyé aucune requête SQL.",
                               latency_s=time.perf_counter() - t0)

        # 3. Validation (lecture seule, une instruction, LIMIT)
        check = validate_sql(sql, self.row_limit)
        if not check.ok:
            return AgentResult(**base, sql=sql, status="invalid_sql", error=check.error,
                               latency_s=time.perf_counter() - t0)

        # 4. Exécution avec le rôle lecteur
        res = execute_query(self.conn, check.sql, self.row_limit)
        return AgentResult(
            **base, sql=check.sql,
            status="ok" if res.ok else "execution_error",
            columns=res.columns, rows=res.rows, row_count=len(res.rows),
            truncated=res.truncated, error=res.error, db_latency_s=res.latency_s,
            latency_s=time.perf_counter() - t0,
        )
