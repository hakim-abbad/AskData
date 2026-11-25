"""Appel du LLM via litellm : une seule interface pour Ollama (local) et les API distantes.

Le modèle est désigné par une chaîne « fournisseur/modèle » lue dans .env (LLM_MODEL) :
  ollama_chat/qwen2.5-coder:7b   -> Ollama local (OLLAMA_BASE_URL)
  openai/gpt-4o-mini, anthropic/..., gemini/...  -> API (clé dans LLM_API_KEY)
Changer de fournisseur ne demande donc aucune modification du code.
"""

from __future__ import annotations

import os
import time

from pydantic import BaseModel

from askdata.config import Settings, get_settings

# litellm télécharge sinon sa table de prix au démarrage : on reste hors ligne
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
import litellm  # noqa: E402

litellm.telemetry = False
litellm.suppress_debug_info = True


class LLMResponse(BaseModel):
    text: str
    model: str
    latency_s: float
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class LLMError(RuntimeError):
    """Erreur d'appel au LLM (serveur arrêté, modèle absent, délai dépassé...)."""


def complete(messages: list[dict], settings: Settings | None = None,
             model: str | None = None) -> LLMResponse:
    """Envoie une conversation (liste de {"role", "content"}) et renvoie le texte produit.

    Température 0 par défaut : à question égale, réponse (quasi) identique, ce qui rend
    les évaluations reproductibles.
    """
    s = settings or get_settings()
    model = model or s.llm_model
    kwargs: dict = {"temperature": s.llm_temperature, "max_tokens": s.llm_max_tokens,
                    "timeout": s.llm_timeout_s}
    if model.startswith(("ollama/", "ollama_chat/")):
        kwargs["api_base"] = s.ollama_base_url
        # Fenêtre de contexte : Ollama tronque silencieusement au-delà (défaut 2048/4096),
        # or le schéma complet d'une base peut dépasser 5 000 tokens.
        kwargs["num_ctx"] = s.llm_num_ctx
        kwargs["seed"] = 42
    elif s.llm_api_key:
        kwargs["api_key"] = s.llm_api_key

    t0 = time.perf_counter()
    try:
        resp = litellm.completion(model=model, messages=messages, **kwargs)
    except Exception as exc:  # litellm uniformise les erreurs de tous les fournisseurs
        raise LLMError(f"Appel LLM impossible ({model}) : {exc}") from exc
    latency = time.perf_counter() - t0
    usage = getattr(resp, "usage", None)
    return LLMResponse(
        text=resp.choices[0].message.content or "",
        model=model,
        latency_s=latency,
        prompt_tokens=getattr(usage, "prompt_tokens", None),
        completion_tokens=getattr(usage, "completion_tokens", None),
    )
