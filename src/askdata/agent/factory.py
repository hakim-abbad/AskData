"""Choix de l'agent par son nom (CLI, interface, évaluation)."""

from __future__ import annotations

from askdata.agent.baseline import BaselineAgent
from askdata.agent.graph import DEFAULT_MAX_ATTEMPTS, GraphAgent

AGENTS = ("baseline", "graph")
DEFAULT_AGENT = "graph"


def make_agent(kind: str = DEFAULT_AGENT, *, max_attempts: int = DEFAULT_MAX_ATTEMPTS,
               prompt_version: str | None = None, **kwargs) -> BaselineAgent:
    """baseline = phase 1 (un seul essai) ; graph = agent v2 avec auto-correction."""
    if prompt_version:
        kwargs["prompt_version"] = prompt_version
    if kind == "baseline":
        return BaselineAgent(**kwargs)
    if kind == "graph":
        return GraphAgent(max_attempts=max_attempts, **kwargs)
    raise ValueError(f"Agent inconnu : {kind} (choix : {', '.join(AGENTS)})")
