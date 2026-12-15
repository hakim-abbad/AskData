"""Traduction « pivot » des questions en darija vers l'anglais (expérience de la partie 09).

Constat (documentation/04) : en darija, l'agent produit des requêtes valides mais répond à
une autre question (19,3 % en alphabet arabe, 6,7 % en lettres latines, contre 60 à 66 % en
français et en anglais). Idée : demander d'abord au LLM une traduction anglaise de la
question (prompt translate_v1, avec un petit lexique de darija courante), puis appliquer
l'agent habituel sur la traduction. Le français et l'anglais ne sont jamais traduits.
"""

from __future__ import annotations

from collections.abc import Callable

from askdata.agent import llm
from askdata.agent.prompts import load_prompt
from askdata.config import Settings, get_settings

TRANSLATE_PROMPT_VERSION = "translate_v1"
DARIJA = ("darija_ar", "darija_latn")


def translate_to_pivot(question: str, language: str | None, settings: Settings | None = None,
                       model: str | None = None,
                       llm_fn: Callable[..., llm.LLMResponse] | None = None
                       ) -> tuple[str | None, float]:
    """Traduction anglaise d'une question en darija ; (None, 0) si inutile ou en échec."""
    if language not in DARIJA:
        return None, 0.0
    msgs = load_prompt(TRANSLATE_PROMPT_VERSION).messages(question=question.strip())
    try:
        resp = (llm_fn or llm.complete)(msgs, settings or get_settings(), model)
    except llm.LLMError:
        return None, 0.0
    lines = [ln.strip().strip('"').strip() for ln in resp.text.strip().splitlines()
             if ln.strip()]
    text = lines[0] if lines else ""
    if not text or "```" in resp.text or len(text) > 4 * len(question) + 50:
        return None, resp.latency_s
    return text, resp.latency_s
