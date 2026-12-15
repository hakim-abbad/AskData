"""Tests de la traduction pivot de la darija (sans LLM ni base)."""

from test_graph_agent import SCHEMA, FakeLLM, fake_executor

from askdata.agent.graph import GraphAgent
from askdata.i18n.translate import translate_to_pivot


def agent(fake, translate=True):
    return GraphAgent(schema=SCHEMA, qualify=False, llm_fn=fake, executor=fake_executor,
                      model="fake", translate=translate)


def test_darija_traduite_puis_sql_sur_la_traduction():
    fake = FakeLLM("How many customers are there?", "```sql\nSELECT COUNT(*) FROM customers\n```")
    res = agent(fake).run("ch7al mn client 3ndna?")
    assert res.status == "ok" and res.language == "darija_latn"
    assert res.translated_question == "How many customers are there?"
    assert "ch7al mn client 3ndna?" in fake.calls[0][-1]["content"]          # traduction
    assert "Question: How many customers are there?" in fake.calls[1][-1]["content"]


def test_francais_jamais_traduit():
    fake = FakeLLM("```sql\nSELECT COUNT(*) FROM customers\n```")
    res = agent(fake).run("Combien de clients avons-nous ?")
    assert res.translated_question is None and len(fake.calls) == 1


def test_option_desactivee():
    fake = FakeLLM("```sql\nSELECT COUNT(*) FROM customers\n```")
    res = agent(fake, translate=False).run("ch7al mn client 3ndna?")
    assert res.translated_question is None and len(fake.calls) == 1


def test_traduction_en_echec_garde_la_question():
    assert translate_to_pivot("شحال من كليان؟", "darija_ar", llm_fn=FakeLLM())[0] is None
    bad = FakeLLM("```sql\nSELECT 1\n```")
    assert translate_to_pivot("ch7al?", "darija_latn", llm_fn=bad)[0] is None
