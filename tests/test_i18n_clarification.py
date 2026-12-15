"""Tests de la détection de langue et de la clarification (phase 3a), sans LLM ni base."""

import pytest
from test_graph_agent import SCHEMA, FakeLLM, fake_executor

from askdata.agent.graph import INTERACTIVE_PROMPT_VERSION, GraphAgent
from askdata.i18n import detect_language


@pytest.mark.parametrize("text, lang", [
    ("Combien de commandes ont été passées en 2024 ?", "fr"),
    ("Liste des vendeurs", "fr"),
    ("How many orders were placed in 2024?", "en"),
    ("Show me the top 10 customers", "en"),
    ("شحال من كوموند تدارت ف 2024؟", "darija_ar"),
    ("ch7al mn commande tdart f 2024?", "darija_latn"),
    ("bghit nchouf lventes dyal lyoum", "darija_latn"),
    ("", "fr"),
])
def test_detect_language(text, lang):
    assert detect_language(text) == lang


def make(fake, clarify=True):
    return GraphAgent(schema=SCHEMA, qualify=False, llm_fn=fake, executor=fake_executor,
                      model="fake", prompt_version=INTERACTIVE_PROMPT_VERSION, clarify=clarify)


def test_question_vague_demande_une_precision():
    fake = FakeLLM("CLARIFY: Quels chiffres voulez-vous : ventes, clients ou produits ?")
    res = make(fake).run("Donne-moi les chiffres.")
    assert res.status == "clarification" and res.sql is None
    assert res.clarification.startswith("Quels chiffres")
    assert res.language == "fr" and len(fake.calls) == 1
    assert "User language: French" in fake.calls[0][-1]["content"]


def test_clarification_desactivee_en_evaluation():
    fake = FakeLLM("CLARIFY: Lesquels ?", "```sql\nSELECT COUNT(*) FROM customers\n```")
    res = make(fake, clarify=False).run("Combien ?")
    assert res.status == "ok" and res.clarification is None and res.attempts == 2


def test_question_claire_pas_de_clarification():
    fake = FakeLLM("```sql\nSELECT COUNT(*) FROM customers\n```")
    res = make(fake).run("How many customers are there?")
    assert res.status == "ok" and res.language == "en" and res.clarification is None
