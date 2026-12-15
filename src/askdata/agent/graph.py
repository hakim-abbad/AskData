"""Agent v2 : génération SQL avec boucle d'auto-correction, orchestrée par LangGraph.

Différences avec la baseline (agent/baseline.py) :
  * prompt v2 (règles issues de l'analyse d'erreurs : colonnes demandées seulement, indice
    appliqué à la lettre, pas d'arrondi, fonctions PostgreSQL uniquement) ;
  * si le SQL est absent, refusé par le validateur ou rejeté par PostgreSQL, l'erreur est
    renvoyée au LLM avec des pistes de correction (tools/error_hints.py), jusqu'à
    `max_attempts` générations au total.

Graphe :

    generate ──► validate ──► execute ──► FIN (succès)
       ▲            │            │
       └── repair ◄─┴────────────┘   (si échec et tentatives restantes)

`max_attempts=1` donne exactement « prompt v2 sans correction » : utile pour mesurer
séparément l'effet du prompt et celui de la boucle (ablation).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypedDict

import psycopg
from langgraph.graph import END, START, StateGraph

from askdata.agent import llm
from askdata.agent.baseline import BaselineAgent
from askdata.agent.models import AgentResult
from askdata.agent.prompts import load_prompt
from askdata.agent.sql_extract import extract_sql
from askdata.config import Settings, get_settings
from askdata.db import connect, execute_query, extract_schema, render_schema
from askdata.db.enrichment import add_table_comments, enrich_schema
from askdata.db.executor import ExecutionResult
from askdata.db.schema import DatabaseSchema
from askdata.i18n import LANG_NAMES, detect_language
from askdata.i18n.translate import translate_to_pivot
from askdata.rag.examples import Example, format_examples
from askdata.rag.schema_selector import SchemaSelector
from askdata.tools.error_hints import repair_hints
from askdata.tools.sql_validator import validate_sql

PROMPT_VERSION = "agent_v2"
ENRICHED_PROMPT_VERSION = "agent_v3"  # v2 + explication des lignes « -- colonne: ... »
EXAMPLES_PROMPT_VERSION = "agent_v4"  # v3 + exemples dynamiques (règle 10, {examples_block})
INTERACTIVE_PROMPT_VERSION = "agent_v5"  # v4 + clarification (règle 11) + langue détectée
CLARIFY_MARK = "CLARIFY:"
REPAIR_PROMPT_VERSION = "repair_v1"
DEFAULT_MAX_ATTEMPTS = 3


class AgentState(TypedDict, total=False):
    question: str
    messages: list[dict]          # conversation envoyée au LLM (s'allonge à chaque correction)
    attempt: int                  # nombre de générations déjà faites
    raw: str                      # dernière réponse brute du LLM
    sql: str | None               # dernier SQL (après validation s'il est passé)
    status: str                   # generated | validated | ok | llm_error | no_sql | ...
    error: str | None
    execution: ExecutionResult | None
    llm_latency_s: float
    prompt_tokens: int
    completion_tokens: int
    trace: list[dict[str, Any]]
    clarification: str | None     # question posée à l'utilisateur (statut clarification)


class GraphAgent(BaselineAgent):
    """Agent Text-to-SQL avec auto-correction (mêmes paramètres que BaselineAgent, plus :).

    Args:
        max_attempts: nombre maximal de générations (1 = pas de correction).
        schema: schéma déjà extrait (tests) ; sinon extrait depuis la connexion.
        enrich: ajouter au schéma les descriptions et valeurs réelles des colonnes
            (askdata.db.enrichment) ; à utiliser avec le prompt agent_v3.
        descriptions_dir: dossier `database_description` de BIRD (évaluation seulement).
        examples: objet qui fournit les exemples dynamiques (askdata.rag.ExampleRetriever,
            méthode `search(question, k)`) ; à utiliser avec le prompt agent_v4.
        n_examples: nombre d'exemples ajoutés au prompt (0 = aucun).
        select_tables: sélection du schéma (askdata.rag.schema_selector) : nombre de tables
            gardées par similarité avec la question, avant ajout des tables « ponts »
            (0 = schéma complet). Sans effet sur une base de moins de 15 tables.
        embedder: encodeur partagé (sinon celui de `examples`, sinon un nouveau).
        clarify: autoriser le LLM à demander une précision au lieu de deviner (interface ;
            prompt agent_v5). Désactivé en évaluation : une question de benchmark a une réponse.
        translate: traduire d'abord les questions en darija vers l'anglais (langue pivot,
            prompt translate_v1) ; le français et l'anglais ne sont jamais traduits.
        llm_fn / executor: dépendances injectables (tests sans LLM ni base).
    """

    def __init__(self, dbname: str | None = None, schemas: list[str] | None = None,
                 search_path: str | None = None, qualify: bool = True,
                 settings: Settings | None = None, prompt_version: str = PROMPT_VERSION,
                 model: str | None = None, row_limit: int | None = None,
                 conn: psycopg.Connection | None = None,
                 max_attempts: int = DEFAULT_MAX_ATTEMPTS,
                 schema: DatabaseSchema | None = None,
                 llm_fn: Callable[..., llm.LLMResponse] | None = None,
                 executor: Callable[..., ExecutionResult] | None = None,
                 enrich: bool = False, descriptions_dir: Path | None = None,
                 examples: Any = None, n_examples: int = 3,
                 select_tables: int = 0, embedder: Any = None, clarify: bool = False,
                 translate: bool = False):
        self.settings = settings or get_settings()
        self.model = model or self.settings.llm_model
        self.row_limit = row_limit or self.settings.row_limit
        self.prompt = load_prompt(prompt_version)
        self.repair_prompt = load_prompt(REPAIR_PROMPT_VERSION)
        self.max_attempts = max(1, max_attempts)
        self._llm = llm_fn or llm.complete
        self._execute = executor or execute_query
        self._own_conn = conn is None and schema is None
        if schema is None:
            self.conn = conn or connect(dbname, search_path=search_path, settings=self.settings)
            self.schema = extract_schema(self.conn, schemas)
        else:
            self.conn = conn
            self.schema = schema
        self.enrich_stats: dict[str, int] = {}
        if enrich and self.conn is not None:
            self.enrich_stats = enrich_schema(self.conn, self.schema, descriptions_dir)
        self.schema_text = render_schema(self.schema, qualify=qualify, annotate=enrich)
        self.examples = examples
        self.n_examples = n_examples if examples is not None else 0
        self._last_examples: list[Example] = []
        self._qualify, self._annotate = qualify, enrich
        self.clarify = clarify
        self.translate = translate
        self._last_translation: str | None = None
        self._translation_latency = 0.0
        self._last_language: str | None = None
        self.selector: SchemaSelector | None = None
        self._last_tables: list[str] = []
        if select_tables > 0:
            if self.conn is not None:
                add_table_comments(self.conn, self.schema)
            if embedder is None:
                embedder = getattr(examples, "embedder", None)
            if embedder is None:
                from askdata.rag.embeddings import Embedder

                embedder = Embedder(self.settings.embedding_model,
                                    device=self.settings.embedding_device)
            self.selector = SchemaSelector(self.schema, embedder, top_k=select_tables)
        self.graph = self._build_graph()

    def build_messages(self, question: str, evidence: str | None = None) -> list[dict]:
        """Prompt initial ; avec exemples dynamiques si un récupérateur est fourni."""
        evidence_block = f"\nHint (domain knowledge): {evidence.strip()}\n" if evidence else ""
        self._last_examples = []
        if self.n_examples > 0:
            try:
                self._last_examples = self.examples.search(question, self.n_examples)
            except Exception:  # banque indisponible : l'agent continue sans exemples
                self._last_examples = []
        self._last_language = detect_language(question)
        self._last_translation, self._translation_latency = None, 0.0
        if self.translate:
            self._last_translation, self._translation_latency = translate_to_pivot(
                question, self._last_language, self.settings, self.model, self._llm)
        if self._last_translation:
            question = self._last_translation
        schema_text = self.schema_text
        self._last_tables = []
        if self.selector is not None and self.selector.active:
            sub = self.selector.select(question)
            self._last_tables = [t.full_name for t in sub.tables]
            schema_text = render_schema(sub, qualify=self._qualify, annotate=self._annotate)
        return self.prompt.messages(schema=schema_text, question=question.strip(),
                                    evidence_block=evidence_block,
                                    examples_block=format_examples(self._last_examples),
                                    language=LANG_NAMES[self._last_language])

    # --- Nœuds du graphe -------------------------------------------------------------------

    def _generate(self, state: AgentState) -> AgentState:
        try:
            resp = self._llm(state["messages"], self.settings, self.model)
        except llm.LLMError as exc:
            return {"status": "llm_error", "error": str(exc)}
        sql = extract_sql(resp.text)
        if self.clarify and resp.text.strip().upper().startswith(CLARIFY_MARK):
            ask = resp.text.strip()[len(CLARIFY_MARK):].strip().splitlines()[0].strip()
            return {"attempt": state.get("attempt", 0) + 1, "raw": resp.text, "sql": None,
                    "status": "clarification", "error": None, "clarification": ask,
                    "llm_latency_s": state.get("llm_latency_s", 0.0) + resp.latency_s,
                    "prompt_tokens": state.get("prompt_tokens", 0) + (resp.prompt_tokens or 0),
                    "completion_tokens": (state.get("completion_tokens", 0)
                                          + (resp.completion_tokens or 0))}
        return {
            "attempt": state.get("attempt", 0) + 1,
            "raw": resp.text,
            "sql": sql,
            "status": "generated" if sql else "no_sql",
            "error": None if sql else "Le modèle n'a renvoyé aucune requête SQL.",
            "messages": state["messages"] + [{"role": "assistant", "content": resp.text}],
            "llm_latency_s": state.get("llm_latency_s", 0.0) + resp.latency_s,
            "prompt_tokens": state.get("prompt_tokens", 0) + (resp.prompt_tokens or 0),
            "completion_tokens": (state.get("completion_tokens", 0)
                                  + (resp.completion_tokens or 0)),
        }

    def _validate(self, state: AgentState) -> AgentState:
        if state["status"] == "no_sql":
            return {}
        check = validate_sql(state["sql"], self.row_limit)
        if not check.ok:
            return {"status": "invalid_sql", "error": check.error}
        return {"status": "validated", "sql": check.sql}

    def _run_sql(self, state: AgentState) -> AgentState:
        res = self._execute(self.conn, state["sql"], self.row_limit)
        return {"execution": res, "status": "ok" if res.ok else "execution_error",
                "error": res.error}

    def _repair(self, state: AgentState) -> AgentState:
        hints = repair_hints(state.get("error"), state.get("sql"), self.schema)
        hints_block = ("Hints:\n" + "\n".join(f"- {h}" for h in hints) + "\n") if hints else ""
        msg = self.repair_prompt.messages(sql=state.get("sql") or "(none)",
                                          error=state.get("error") or "unknown error",
                                          hints_block=hints_block)
        return {"messages": state["messages"] + msg}

    def _record(self, state: AgentState) -> AgentState:
        """Note la tentative qui vient de se terminer (succès ou échec) dans la trace."""
        entry = {"attempt": state.get("attempt", 0), "sql": state.get("sql"),
                 "status": state.get("status"), "error": state.get("error")}
        return {"trace": state.get("trace", []) + [entry]}

    # --- Routage ---------------------------------------------------------------------------

    def _after_generate(self, state: AgentState) -> str:
        return END if state["status"] in ("llm_error", "clarification") else "validate"

    def _after_validate(self, state: AgentState) -> str:
        return "execute" if state["status"] == "validated" else "record"

    def _after_record(self, state: AgentState) -> str:
        if state["status"] in ("ok", "llm_error"):
            return END
        return "repair" if state.get("attempt", 0) < self.max_attempts else END

    def _build_graph(self):
        g = StateGraph(AgentState)
        g.add_node("generate", self._generate)
        g.add_node("validate", self._validate)
        g.add_node("execute", self._run_sql)
        g.add_node("record", self._record)
        g.add_node("repair", self._repair)
        g.add_edge(START, "generate")
        g.add_conditional_edges("generate", self._after_generate, ["validate", END])
        g.add_conditional_edges("validate", self._after_validate, ["execute", "record"])
        g.add_edge("execute", "record")
        g.add_conditional_edges("record", self._after_record, ["repair", END])
        g.add_edge("repair", "generate")
        return g.compile()

    # --- Point d'entrée --------------------------------------------------------------------

    def run(self, question: str, evidence: str | None = None) -> AgentResult:
        """Répond à une question. Ne lève jamais d'exception : l'échec est dans `status`."""
        t0 = time.perf_counter()
        init: AgentState = {"question": question,
                            "messages": self.build_messages(question, evidence),
                            "attempt": 0, "trace": []}
        # 2 nœuds par passage minimum, 5 par correction : marge large pour LangGraph
        final = self.graph.invoke(init, {"recursion_limit": 10 + 6 * self.max_attempts})

        status = final.get("status", "llm_error")
        if status == "validated":  # ne devrait pas arriver : sécurité
            status = "execution_error"
        res: ExecutionResult | None = final.get("execution") if status == "ok" else None
        return AgentResult(
            question=question, model=self.model, prompt_version=self.prompt.version,
            sql=final.get("sql"), status=status,
            error=None if status == "ok" else final.get("error"),
            columns=res.columns if res else [], rows=res.rows if res else [],
            row_count=len(res.rows) if res else 0, truncated=res.truncated if res else False,
            db_latency_s=res.latency_s if res else 0.0,
            raw_llm_output=final.get("raw"),
            llm_latency_s=final.get("llm_latency_s", 0.0) + self._translation_latency,
            prompt_tokens=final.get("prompt_tokens"),
            completion_tokens=final.get("completion_tokens"),
            attempts=max(1, final.get("attempt", 1)), trace=final.get("trace", []),
            examples=[e.as_dict() for e in self._last_examples],
            tables=self._last_tables, language=self._last_language,
            clarification=final.get("clarification") if status == "clarification" else None,
            translated_question=self._last_translation,
            latency_s=time.perf_counter() - t0,
        )
