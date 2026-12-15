"""Résultat structuré renvoyé par l'agent (CLI, interface, évaluation)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

Status = Literal[
    "ok",               # SQL valide, exécuté, résultat disponible
    "llm_error",        # le LLM n'a pas répondu (serveur arrêté, délai...)
    "no_sql",           # aucune requête trouvée dans la réponse du LLM
    "invalid_sql",      # refusé par le validateur (syntaxe, écriture, plusieurs instructions)
    "execution_error",  # accepté par le validateur mais PostgreSQL a renvoyé une erreur
    "clarification",    # question trop vague : l'agent demande une précision (interface)
]


class AgentResult(BaseModel):
    question: str
    sql: str | None = None             # SQL réellement exécuté (après validation / LIMIT)
    status: Status
    columns: list[str] = Field(default_factory=list)
    rows: list[tuple[Any, ...]] = Field(default_factory=list)
    row_count: int = 0
    truncated: bool = False
    error: str | None = None
    latency_s: float = 0.0             # temps total (LLM + validation + exécution)
    llm_latency_s: float = 0.0
    db_latency_s: float = 0.0
    raw_llm_output: str | None = None  # texte brut du LLM, utile pour le débogage
    model: str | None = None
    prompt_version: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    attempts: int = 1                  # nombre d'appels de génération (1 = sans correction)
    trace: list[dict[str, Any]] = Field(default_factory=list)  # une entrée par tentative
    examples: list[dict[str, Any]] = Field(default_factory=list)  # exemples ajoutés au prompt
    tables: list[str] = Field(default_factory=list)  # tables gardées (sélection du schéma)
    language: str | None = None        # langue détectée : fr, en, darija_ar, darija_latn
    clarification: str | None = None   # question posée à l'utilisateur (statut clarification)
    translated_question: str | None = None  # traduction pivot envoyée au LLM (darija)
