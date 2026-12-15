"""API REST d'AskData (partie 11).

Lancement local :   uv run uvicorn askdata.api.main:app --port 8000
Documentation interactive (générée par FastAPI) : http://localhost:8000/docs

Routes :
  GET  /health  état de la base et du serveur de LLM
  POST /ask     question en langage naturel -> SQL, lignes, graphique, explication

L'API réutilise exactement l'agent de l'interface (schéma enrichi, prompt agent_v5 avec
demande de précision) et la réponse complète de la partie 10. Elle n'ajoute aucun droit :
l'agent se connecte toujours avec le rôle askdata_reader.
"""

from __future__ import annotations

import datetime as dt
import threading
import time
import urllib.request
from collections.abc import Callable
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from askdata.agent.answer import build_answer, chart_data
from askdata.config import get_settings

MAX_QUESTION_CHARS = 1000


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS,
                          description="Question en français, anglais ou darija")
    explain: bool | None = Field(default=None, description="Explication par le LLM "
                                 "(défaut : variable EXPLAIN)")
    max_rows: int = Field(default=100, ge=1, le=1000, description="Lignes renvoyées au maximum")


class ChartOut(BaseModel):
    kind: str
    x: str | None = None
    y: str | None = None
    title: str = ""
    data: list[dict[str, Any]] = Field(default_factory=list)


class AskResponse(BaseModel):
    question: str
    status: str  # ok | clarification | no_sql | invalid_sql | execution_error | llm_error
    language: str | None = None
    clarification: str | None = None
    sql: str | None = None
    columns: list[str] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)
    row_count: int = 0
    rows_returned: int = 0
    truncated: bool = False
    explanation: str | None = None
    chart: ChartOut | None = None
    attempts: int = 1
    error: str | None = None
    latency_s: float = 0.0


class HealthResponse(BaseModel):
    status: str               # ok | degraded
    database: bool
    llm: bool
    model: str
    tables: int


def _json_value(v: Any) -> Any:
    """Valeurs PostgreSQL -> JSON (Decimal, dates, octets...)."""
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, dt.date | dt.datetime | dt.time):
        return v.isoformat()
    if isinstance(v, bytes | memoryview):
        return f"<{len(bytes(v))} octets>"
    if isinstance(v, list | tuple):
        return [_json_value(x) for x in v]
    return v


def _default_agent_factory():
    from askdata.agent.factory import make_agent
    from askdata.agent.graph import INTERACTIVE_PROMPT_VERSION

    s = get_settings()
    extra = {"select_tables": s.select_tables} if s.select_tables > 0 else {}
    return make_agent("graph", enrich=True, prompt_version=INTERACTIVE_PROMPT_VERSION,
                      clarify=True, **extra)


def create_app(agent_factory: Callable[[], Any] | None = None,
               answer_fn: Callable[..., Any] = build_answer,
               llm_ping: Callable[[], bool] | None = None) -> FastAPI:
    """Fabrique de l'application (les dépendances sont injectables pour les tests)."""
    state: dict[str, Any] = {"agent": None, "error": None}
    lock = threading.Lock()   # une connexion psycopg n'est pas partagée entre threads

    def get_agent():
        if state["agent"] is None:
            try:
                state["agent"] = (agent_factory or _default_agent_factory)()
                state["error"] = None
            except Exception as exc:  # base arrêtée, mot de passe faux...
                state["error"] = str(exc)
                raise HTTPException(status_code=503,
                                    detail=f"Agent indisponible : {exc}") from exc
        return state["agent"]

    def default_ping() -> bool:
        s = get_settings()
        if not s.llm_model.startswith(("ollama/", "ollama_chat/")):
            return bool(s.llm_api_key)
        try:
            with urllib.request.urlopen(f"{s.ollama_base_url}/api/tags", timeout=2) as r:
                return r.status == 200
        except Exception:
            return False

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        agent = state.get("agent")
        if agent is not None and getattr(agent, "conn", None) is not None:
            try:
                agent.conn.close()
            except Exception:
                pass

    app = FastAPI(title="AskData API", version="1.0",
                  description="Agent Text-to-SQL multilingue (français, anglais, darija) en "
                              "lecture seule sur PostgreSQL.", lifespan=lifespan)

    @app.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        db_ok, n_tables = False, 0
        try:
            agent = get_agent()
            n_tables = len(agent.schema.tables)
            with lock:
                if agent.conn is not None:
                    agent.conn.execute("SELECT 1")
            db_ok = True
        except Exception:
            db_ok = False
        llm_ok = (llm_ping or default_ping)()
        return HealthResponse(status="ok" if db_ok and llm_ok else "degraded",
                              database=db_ok, llm=llm_ok, model=get_settings().llm_model,
                              tables=n_tables)

    @app.post("/ask", response_model=AskResponse)
    def ask(req: AskRequest) -> AskResponse:
        question = req.question.strip()
        if not question:
            raise HTTPException(status_code=422, detail="Question vide.")
        agent = get_agent()
        t0 = time.perf_counter()
        with lock:
            result = agent.run(question)
        out = AskResponse(question=question, status=result.status, language=result.language,
                          clarification=result.clarification, sql=result.sql,
                          attempts=result.attempts, error=result.error)
        if result.status == "ok":
            explain = get_settings().explain if req.explain is None else req.explain
            answer = answer_fn(result, with_explanation=explain)
            rows = result.rows[: req.max_rows]
            out.columns = list(result.columns)
            out.rows = [[_json_value(v) for v in r] for r in rows]
            out.row_count = result.row_count
            out.rows_returned = len(rows)
            out.truncated = result.truncated or len(rows) < result.row_count
            out.explanation = answer.explanation or None
            spec = answer.chart
            out.chart = ChartOut(kind=spec.kind, x=spec.x, y=spec.y, title=spec.title,
                                 data=[{k: _json_value(v) for k, v in p.items()}
                                       for p in chart_data(spec, result.columns, result.rows)])
        out.latency_s = time.perf_counter() - t0
        return out

    return app


app = create_app()
