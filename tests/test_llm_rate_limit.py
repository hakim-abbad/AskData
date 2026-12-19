"""Nouvel essai automatique quand une API répond « trop de requêtes » (offre gratuite)."""

import litellm
import pytest

from askdata.agent import llm
from askdata.config import Settings


class _Resp:
    class _Choice:
        class _Msg:
            content = "SELECT 1"
        message = _Msg()
    choices = [_Choice()]
    usage = None


def _rate_limit():
    return litellm.RateLimitError(message="429", llm_provider="gemini", model="gemini/x")


def test_reessaie_apres_limite_de_requetes(monkeypatch):
    calls, waits = [], []

    def fake(**kw):
        calls.append(1)
        if len(calls) < 3:
            raise _rate_limit()
        return _Resp()

    monkeypatch.setattr(litellm, "completion", fake)
    monkeypatch.setattr(llm, "_sleep", waits.append)
    r = llm.complete([{"role": "user", "content": "q"}], Settings(), "gemini/x")
    assert r.text == "SELECT 1"
    assert len(calls) == 3
    assert waits == list(llm.RATE_LIMIT_WAITS_S[:2])
    assert 0 <= r.latency_s < 5     # les attentes ne comptent pas dans la latence


def test_abandon_apres_toutes_les_attentes(monkeypatch):
    def fake(**kw):
        raise _rate_limit()

    monkeypatch.setattr(litellm, "completion", fake)
    monkeypatch.setattr(llm, "_sleep", lambda s: None)
    with pytest.raises(llm.LLMError, match="Limite de requêtes"):
        llm.complete([{"role": "user", "content": "q"}], Settings(), "gemini/x")


def test_autre_erreur_sans_nouvel_essai(monkeypatch):
    calls = []

    def fake(**kw):
        calls.append(1)
        raise RuntimeError("serveur arrêté")

    monkeypatch.setattr(litellm, "completion", fake)
    monkeypatch.setattr(llm, "_sleep", lambda s: None)
    with pytest.raises(llm.LLMError, match="Appel LLM impossible"):
        llm.complete([{"role": "user", "content": "q"}], Settings(), "gemini/x")
    assert len(calls) == 1


def test_temperature_envoyee_aux_api(monkeypatch):
    seen = {}

    def fake(**kw):
        seen.update(kw)
        return _Resp()

    monkeypatch.setattr(litellm, "completion", fake)
    llm.complete([{"role": "user", "content": "q"}], Settings(), "gemini/x")
    assert seen["temperature"] == 0.0
    assert seen["allowed_openai_params"] == ["temperature"]
